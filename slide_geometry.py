"""Independent local slide text geometry. Recognition is for position checks only;
Gemini remains responsible for transcribing and translating meaning."""
import csv
import io
import re
import shutil
import subprocess
from difflib import SequenceMatcher
from collections import defaultdict

import pymupdf as pdf
import numpy as np
from PIL import Image, ImageOps

def words(value):
    return re.findall(r"[a-z0-9]+|[:;]",value.lower())

def plain_native(page):
    if page.get_image_info() or not page.get_text().strip():
        return False
    # A white paper slide with only unfilled rules, not colored diagram panels.
    for d in page.get_drawings():
        fill=d.get("fill")
        if fill and min(fill)<.96 and d["rect"].get_area()>.003*page.rect.get_area():
            return False
    return True

def native_words(page):
    result=[]
    # PDF text can be invisible or painted over by a full-slide image.
    # Such text cannot supersede the visible image's locally measured words.
    trace=[(pdf.Rect(t["bbox"]),t["seqno"]) for t in page.get_texttrace()
           if t.get("opacity",1)>0 and t.get("type",0)!=3 and "seqno" in t]
    cover=[(i,pdf.Rect(box)) for i,(kind,box,*_) in enumerate(page.get_bboxlog()) if kind=="fill-image"]
    for x0,y0,x1,y1,t,b,l,_ in page.get_text("words"):
        r=pdf.Rect(x0,y0,x1,y1)
        if r.is_empty:continue
        visible=any((r&q).get_area()>.35*r.get_area() and not any(
            j>seq and (r&im).get_area()>=.90*r.get_area() for j,im in cover)
            for q,seq in trace)
        if not visible:continue
        if page.rotation:
            r=r*page.rotation_matrix
        for token in words(t):
            result.append((token,r,(b,l),100))
    return result

def raster_words(image,page_rect,psm=11):
    exe=shutil.which("tesseract")
    if not exe:
        raise ValueError("slide_geometry_unavailable")
    buf=io.BytesIO()
    Image.fromarray(image).save(buf,format="PNG",dpi=(96,96))
    try:
        run=subprocess.run([exe,"stdin","stdout","-l","eng","--psm",str(psm),"tsv"],
                           input=buf.getvalue(),capture_output=True,timeout=55,check=True)
    except (OSError,subprocess.SubprocessError):
        raise ValueError("slide_geometry_unavailable") from None
    h,w=image.shape[:2]; out=[]
    for row in csv.DictReader(io.StringIO(run.stdout.decode("utf-8",errors="replace")),delimiter="\t"):
        try:
            conf=float(row["conf"])
            if conf<20:
                continue
            x,y,ww,hh=[int(row[k]) for k in ("left","top","width","height")]
            r=pdf.Rect(page_rect.x0+x*page_rect.width/w,page_rect.y0+y*page_rect.height/h,page_rect.x0+(x+ww)*page_rect.width/w,page_rect.y0+(y+hh)*page_rect.height/h)
            if r.is_empty: continue
            group=tuple(row[k] for k in ("block_num","par_num","line_num"))
            for token in words(row.get("text","")):
                out.append((token,r,group,conf))
        except (KeyError,ValueError,TypeError):
            continue
    return out

def _similar(a,b):
    if a==b:return 1.
    if min(len(a),len(b))<4:return 0.
    return SequenceMatcher(None,a,b,autojunk=False).ratio()

def _dist(a,b):
    return max(0,a.x0-b.x1,b.x0-a.x1), max(0,a.y0-b.y1,b.y0-a.y1)

def _edge_fill(crop):
    """Median border color of a crop for OCR padding only (never written to slide)."""
    top,bot,left,right=crop[0],crop[-1],crop[:,0],crop[:,-1]
    edges=np.concatenate([top,bot,left,right],axis=0)
    med=np.median(edges,axis=0)
    if crop.ndim==3:
        return tuple(int(v) for v in np.rint(med))
    return int(round(float(med)))

def _upscale_for_ocr(crop, min_height=96, max_scale=3):
    hpx=crop.shape[0]
    if hpx>=min_height or hpx<=0:
        return crop,1
    scale=min(max_scale,max(2,int(np.ceil(min_height/hpx))))
    im=Image.fromarray(crop)
    resized=im.resize((im.width*scale,im.height*scale),Image.BICUBIC)
    return np.array(resized),scale

def _local_ocr_views(image, near, page_rect, *, contrast_only=False, psms=(6,)):
    """Yield (ocr_array, mapped_region, psm) detection views for a local crop.
    All preprocessing (upscale, edge-median padding, polarity inversion, contrast
    thresholding) is strictly OCR input and never modifies the output slide."""
    hpx,wpx=image.shape[:2]
    w,h=page_rect.width,page_rect.height
    x0,y0=int(near.x0*wpx/w),int(near.y0*hpx/h)
    x1,y1=int(np.ceil(near.x1*wpx/w)),int(np.ceil(near.y1*hpx/h))
    crop=image[y0:y1,x0:x1]
    if min(crop.shape[:2])<5:
        return
    scaled,scale=_upscale_for_ocr(crop)
    border=16

    def mapped_region():
        return pdf.Rect((x0-border/scale)*w/wpx,(y0-border/scale)*h/hpx,
                        (x1+border/scale)*w/wpx,(y1+border/scale)*h/hpx)

    if not contrast_only:
        edge_color=_edge_fill(scaled)
        padded=np.array(ImageOps.expand(Image.fromarray(scaled),border=border,fill=edge_color))
        reg=mapped_region()
        for psm in psms:
            yield padded,reg,psm

    gray=np.array(Image.fromarray(scaled).convert("L"))
    med=float(np.median(gray))
    hi=float(np.percentile(gray,95))
    lo=float(np.percentile(gray,5))
    # Decide primary polarity from background vs ink contrast. Dark/colored
    # banners (e.g., white text on navy/teal) often have brighter ink than bg.
    bright_ink=(med<120) or ((hi-med)>(med-lo)*1.15 and hi>200)
    polarities=(255-gray,gray) if bright_ink else (gray,255-gray)
    reg=mapped_region()
    # Try primary polarity first across thresholds; only try opposite polarity
    # as a fallback for tinted/mid-tone diagram banners.
    for idx,g in enumerate(polarities):
        cuts=(100,150,75) if idx==0 else (110,80)
        for cut in cuts:
            bitmap=Image.fromarray(np.uint8(np.where(g<cut,0,255)))
            bitmap=ImageOps.expand(bitmap,border=border,fill=255)
            yield np.array(bitmap),reg,psms[0]

def _match_phrase(hint, expected, detected, excluded, w, h, max_dx, max_dy):
    """Find best coherent token assignment without mutating `excluded`."""
    found=[]; groups=set(); local_used=set()
    for token in expected:
        candidates=[]
        for k,(value,r,group,conf) in enumerate(detected):
            if k in excluded or k in local_used:continue
            similarity=_similar(token,value)
            if similarity<.72:continue
            dx,dy=_dist(r,hint)
            if dx>max_dx or dy>max_dy:continue
            cx=abs((r.x0+r.x1-hint.x0-hint.x1)/2)/w
            cy=abs((r.y0+r.y1-hint.y0-hint.y1)/h)
            score=similarity*4-(dx/w+dy/h)*7-(cx+cy)*.45+(.3 if group in groups else 0)+conf/900
            candidates.append((score,k))
        if candidates:
            k=max(candidates)[1]
            local_used.add(k);found.append(k);groups.add(detected[k][2])
    weight=sum(len(detected[k][0]) for k in found)
    return found,weight

def _mark_covered_tokens(used, detected, newregions, expected):
    """Mark global tokens covered by an accepted local re-read so neighboring
    phrases cannot claim the same physical label."""
    if not expected:
        return
    for k,(value,r,_,_) in enumerate(detected):
        if k in used:continue
        if not any(_similar(tok,value)>=.72 for tok in expected):continue
        if any((r&nr).get_area()>=.45*max(1e-6,min(r.get_area(),nr.get_area())) for nr in newregions):
            used.add(k)

def _re_read_local(page, hint, b, expected, image, base_weight):
    """Unified local crop re-read using edge-median padding, upscaling, and
    polarity-aware contrast views. Does not relax lexical verification."""
    w,h=page.rect.width,page.rect.height
    original_area=hint.get_area()
    attempts=((.015,.018,(6,)),(.012,.045,(6,)),(.025,.028,(6,)),(.04,.045,(11,7)))
    if len(expected)<=5:
        attempts=((.008,.010,(6,)),)+attempts
    minimum=.90 if len(expected)<=5 else .63
    needed_weight=max(base_weight*.90,sum(map(len,expected))*minimum)
    best=None
    for ax,ay,psms in attempts:
        near=(hint+pdf.Rect(-ax*w,-ay*h,ax*w,ay*h))&page.rect
        if near.width<2 or near.height<2:continue
        for ocr_img,region,psm in _local_ocr_views(image,near,page.rect,contrast_only=False,psms=psms):
            local=raster_words(ocr_img,region,psm)
            if not local:continue
            try:
                mapped,local_used=locate(page,[(hint,b)],local)
            except ValueError:
                continue
            newrect,_,newregions=mapped[0]
            if not newregions:continue
            local_weight=sum(len(local[k][0]) for k in local_used)
            # Every matched rect must lie inside the local crop (unclipped).
            inside=all(r.x0>near.x0+.5 and r.x1<near.x1-.5 and
                       r.y0>near.y0+.5 and r.y1<near.y1-.5 for r in newregions)
            complete_short=(len(expected)>5 or (len(local_used)==len(expected) and inside))
            area_ok=(newrect.get_area()<max(2.2*original_area,1.0)
                     or (inside and newrect.get_area()<=1.05*near.get_area()))
            if complete_short and local_weight>=needed_weight and area_ok:
                # Reject a border-swallowing reading if lines overlap heavily or
                # a single line towers over the hint; prefer tightest clean view.
                lines_overlap=any((a&c).get_area()>.15*min(a.get_area(),c.get_area())
                                  for idx,a in enumerate(newregions) for c in newregions[idx+1:])
                tall_single=any(r.height>max(24,hint.height*.95) for r in newregions) if len(newregions)>=2 else False
                conf=sum(local[k][3] for k in local_used)/max(1,len(local_used))
                score=(not lines_overlap and not tall_single, -newrect.get_area(), conf)
                if best is None or score>best[0]:
                    best=(score,newregions)
                if not lines_overlap and not tall_single and conf>=80:
                    return newregions
    return best[1] if best is not None else None

def _token_owners(rows, detected, w, h):
    """Map each detected token to a unique owning phrase index when it lies
    clearly inside that phrase's hint box (or is strongly closer to it than
    to any other lexically matching phrase). Prevents stealing even inside the
    tight proximity window."""
    owners={}
    expected_per_row=[words(b["original"]) for _,b in rows]
    for k,(val,r,_,_) in enumerate(detected):
        inside=[]
        matching=[]
        for j,(jh,_) in enumerate(rows):
            oexp=expected_per_row[j]
            if not oexp or not any(_similar(t,val)>=.72 for t in oexp):
                continue
            dx,dy=_dist(r,jh)
            cx=abs((r.x0+r.x1-jh.x0-jh.x1)/2)/w
            cy=abs((r.y0+r.y1-jh.y0-jh.y1)/h)
            matching.append((dx/w+dy/h,cx+cy,j))
            if (r&jh).get_area()>=.45*max(1e-6,r.get_area()):
                inside.append(j)
        if len(inside)==1:
            owners[k]=inside[0]
        elif not inside and len(matching)>=2:
            matching.sort()
            best_d,_,best_j=matching[0]
            next_d,_,_=matching[1]
            # Only lock when best phrase is strictly inside tight range and
            # noticeably closer than the runner-up.
            if best_d<=.06 and best_d<next_d*.5:
                owners[k]=best_j
    return owners

def locate(page, rows, detected, image=None):
    """Match model's source words to independently measured text boxes.
    Only these measured coordinates may be used for erase masks."""
    used=set(); results=[]
    w,h=page.rect.width,page.rect.height
    # Process more distinctive longer text first; repeated short labels use
    # tight proximity first so farther phrases cannot steal their tokens.
    order=sorted(range(len(rows)),key=lambda i: -sum(len(t) for t in words(rows[i][1]["original"])))
    owners=_token_owners(rows,detected,w,h)
    matches={}
    complete_owners=set()
    for i in order:
        hint,b=rows[i]; expected=words(b["original"])
        if not expected:
            # Numeric markers and punctuation may remain unchanged.
            if b.get("keep"): matches[i]=[];continue
            raise ValueError("slide_geometry_missing")
        target_weight=sum(map(len,expected))
        # Never allow either tight OR wide matching to steal a token uniquely
        # owned by another phrase's hint box.
        blocked=set(used)
        for k,o in owners.items():
            # A fully matched owner cannot need its unused duplicate tokens.
            # Actual assigned tokens stay in `used`; incomplete owners keep their reservation.
            if o!=i and o not in complete_owners:blocked.add(k)
        # Prefer tight proximity first so repeated words (e.g. callout vs list)
        # stay spatially coherent inside their own phrase.
        found,weight=_match_phrase(hint,expected,detected,blocked,w,h,w*.075,h*.075)
        if weight<target_weight*.95:
            reserved=set(blocked)
            for j,(ohint,ob) in enumerate(rows):
                if j==i or j in complete_owners:continue
                oexp=words(ob["original"])
                if not oexp:continue
                for k,(val,r,_,_) in enumerate(detected):
                    if k in reserved:continue
                    dx,dy=_dist(r,ohint)
                    if dx<=w*.075 and dy<=h*.075 and any(_similar(t,val)>=.72 for t in oexp):
                        reserved.add(k)
            wide_found,wide_weight=_match_phrase(hint,expected,detected,reserved,w,h,w*.18,h*.16)
            if wide_weight>weight:
                found,weight=wide_found,wide_weight
        # A missing short OCR word is tolerable only if enough of the source
        # phrase is localized, and the post-erasure visual check still passes.
        if image is not None:
            original_area=hint.get_area()
            measured=pdf.Rect()
            for k in found:measured|=detected[k][1]
            low_conf=any(detected[k][3]<65 for k in found)
            overlap_err=(len(found)>=2 and any(
                detected[a][2]!=detected[b_][2] and
                (detected[a][1]&detected[b_][1]).get_area()>.15*min(detected[a][1].get_area(),detected[b_][1].get_area())
                for idx,a in enumerate(found) for b_ in found[idx+1:]))
            weak=(not found or weight<target_weight*.95 or low_conf or overlap_err or
                  measured.get_area()>1.35*original_area or measured.height>1.35*hint.height or
                  any(detected[k][1].get_area()>1.5*original_area for k in found))
            if weak:
                newregions=_re_read_local(page,hint,b,expected,image,weight)
                if newregions:
                    # Only commit tokens once the phrase is actually solved,
                    # and reserve global tokens covered by the local re-read.
                    _mark_covered_tokens(used,detected,newregions,expected)
                    matches[i]=(found,newregions)
                    continue
        complete_global=len(found)==len(expected) and weight>=target_weight*.95
        if found and image is not None and not b.get("keep"):
            for k,(value,r,group,conf) in enumerate(detected):
                if k in used or value not in (":",";"):continue
                if any(abs(r.y0-detected[j][1].y0)<max(5,detected[j][1].height*.6)
                       and 0<=r.x0-detected[j][1].x1<=max(8,detected[j][1].height*.7) for j in found):
                    found.append(k)
        if not found or weight<max(1,target_weight*.63):
            if b.get("keep"):
                matches[i]=[];continue
            raise ValueError(f"slide_geometry_missing_b{i+1}")
        used.update(found)
        matches[i]=found
        if complete_global:
            complete_owners.add(i)
    for i,(hint,b) in enumerate(rows):
        found=matches[i]
        if isinstance(found,tuple):
            _,rects=found
            union=pdf.Rect(rects[0])
            for r in rects[1:]:union|=r
            results.append((union,b,rects))
            continue
        if not found:
            results.append((hint,b,[]));continue
        groups=defaultdict(list)
        for k in found: groups[detected[k][2]].append(detected[k][1])
        rects=[]
        for line in groups.values():
            line.sort(key=lambda v:v.x0)
            r=pdf.Rect(line[0])
            for q in line[1:]:
                if q.x0-r.x1<=max(10,2.0*r.height):r|=q
                else:rects.append(r);r=pdf.Rect(q)
            rects.append(r)
        union=pdf.Rect(rects[0])
        for r in rects[1:]:union|=r
        results.append((union,b,rects))
    if image is not None:
        results=_refine_overlapping_regions(page,rows,results,image,detected)
    return results,used

def _refine_overlapping_regions(page,rows,results,image,detected=()):
    """Re-read text in conflicting OCR rectangles; do not relax mask checks."""
    def conflicts(regions,others):
        return sum((r&q).get_area()/max(1,min(r.get_area(),q.get_area()))
                   for r in regions for q in others
                   if (r&q).get_area()>.2*min(r.get_area(),q.get_area()))
    for i,(rect,b,regions) in enumerate(results):
        others=[q for j,(_,_,rs) in enumerate(results) if j!=i for q in rs]
        if not regions or not conflicts(regions,others) or b.get("keep"):continue
        hint=rows[i][0]
        expected=words(b["original"])
        if not expected:continue
        best=None
        crops=[]
        exact=[r for token,r,_,conf in detected if token in expected and conf>=80
               and (r&hint).get_area()>=.6*r.get_area()]
        if len(exact)>=2:
            shortest=min(exact,key=lambda r:r.height)
            if all((r&pdf.Rect(r.x0,shortest.y0,r.x1,shortest.y1)).height>=.6*min(r.height,shortest.height)
                   for r in exact):
                crops.append(pdf.Rect(hint.x0-2,shortest.y0-5,hint.x1+2,shortest.y1+5))
        crops.extend(hint+pdf.Rect(-pad,-pad,pad,pad) for pad in (2,5,10))
        for crop_rect in crops:
            near=crop_rect&page.rect
            for ocr_img,region,psm in _local_ocr_views(image,near,page.rect,contrast_only=True,psms=(6,)):
                local=raster_words(ocr_img,region,psm)
                try:
                    mapped,indices=locate(page,[(hint,b)],local)
                except ValueError:continue
                if len(indices)!=len(expected) or any(not any(_similar(word,local[k][0])>=.90 for k in indices) for word in expected):
                    continue
                nr,_,rs=mapped[0]
                if not rs or any(q.x0<near.x0+.5 or q.y0<near.y0+.5 or q.x1>near.x1-.5 or q.y1>near.y1-.5 for q in rs):
                    continue
                if nr.get_area()>1.2*rect.get_area() or conflicts(rs,others):continue
                quality=sum(local[k][3] for k in indices)/len(indices)
                candidate=(quality,nr,rs)
                if best is None or quality>best[0]:best=candidate
            if best is not None:break
        if best is not None:results[i]=(best[1],b,best[2])
    return results

def verify_clean(image,page,detections,regions,used,kept):
    """Reject visible surviving source English, even when PDF text is Arabic."""
    after=raster_words(image,page.rect)
    for k,(token,r,_,conf) in enumerate(detections):
        if any((r&q).get_area()>.25*r.get_area() for q in kept):continue
        if len(token)<3 or not token.isalpha() or (k not in used and conf<75):continue
        for v,s,_,score in after:
            if score<35:continue
            if _similar(token,v)>=.85 and (r&s).get_area()>=.22*min(r.get_area(),s.get_area()):
                raise ValueError("slide_residual_english")
