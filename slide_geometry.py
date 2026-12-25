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
from PIL import Image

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

def locate(page, rows, detected, image=None):
    """Match model's source words to independently measured text boxes.
    Only these measured coordinates may be used for erase masks."""
    used=set(); results=[]
    w,h=page.rect.width,page.rect.height
    # Process more distinctive longer text first; repeated short labels use proximity.
    order=sorted(range(len(rows)),key=lambda i: -sum(len(t) for t in words(rows[i][1]["original"])))
    matches={}
    for i in order:
        hint,b=rows[i]; expected=words(b["original"])
        if not expected:
            # Numeric markers and punctuation may remain unchanged.
            if b.get("keep"): matches[i]=[];continue
            raise ValueError("slide_geometry_missing")
        found=[]; groups=set()
        for token in expected:
            candidates=[]
            for k,(value,r,group,conf) in enumerate(detected):
                if k in used:continue
                similarity=_similar(token,value)
                if similarity<.72:continue
                dx,dy=_dist(r,hint)
                if dx>w*.18 or dy>h*.16:continue
                # Center distance matters when repeated words occur in one column.
                cx=abs((r.x0+r.x1-hint.x0-hint.x1)/2)/w
                cy=abs((r.y0+r.y1-hint.y0-hint.y1)/2)/h
                score=similarity*4-(dx/w+dy/h)*7-(cx+cy)*.45+(.3 if group in groups else 0)+conf/900
                candidates.append((score,k))
            if candidates:
                k=max(candidates)[1];used.add(k);found.append(k);groups.add(detected[k][2])
        weight=sum(len(detected[k][0]) for k in found)
        # A missing short OCR word is tolerable only if enough of the source
        # phrase is localized, and the post-erasure visual check still passes.
        if image is not None:
            original_area=hint.get_area()
            measured=pdf.Rect()
            for k in found:measured|=detected[k][1]
            weak=(weight<sum(map(len,expected))*.95 or
                  measured.get_area()>1.35*original_area or measured.height>1.35*hint.height or
                  any(detected[k][1].get_area()>1.5*original_area for k in found))
            if weak:
                # The sparse page OCR sometimes includes a panel border in a
                # word box or drops a short second line. Re-read only the
                # nearby crop, independently of the approximate coordinates.
                hpx,wpx=image.shape[:2]
                # Try bounded alternate local views only for a weak/missing
                # match. No network request and no guessed erase boxes.
                attempts=((.025,.026,6),(.04,.04,11),(.04,.04,7))
                solved=False
                for ax,ay,psm in attempts:
                    near=(hint+pdf.Rect(-ax*w,-ay*h,ax*w,ay*h))&page.rect
                    x0,y0=int(near.x0*wpx/w),int(near.y0*hpx/h)
                    x1,y1=int(np.ceil(near.x1*wpx/w)),int(np.ceil(near.y1*hpx/h))
                    crop=image[y0:y1,x0:x1]
                    if min(crop.shape[:2])<5:continue
                    region=pdf.Rect(x0*w/wpx,y0*h/hpx,x1*w/wpx,y1*h/hpx)
                    local=raster_words(crop,region,psm)
                    try:
                        mapped,local_used=locate(page,[(hint,b)],local)
                        newrect,nblock,newregions=mapped[0]
                        local_weight=sum(len(local[k][0]) for k in local_used)
                        if (newregions and local_weight>=max(weight*.90,sum(map(len,expected))*.63)
                                and newrect.get_area()<max(1.8*original_area,1)):
                            matches[i]=(found,newregions)
                            solved=True;break
                    except ValueError:
                        pass
                if solved:continue
        if found and image is not None and not b.get("keep"):
            for k,(value,r,group,conf) in enumerate(detected):
                if k in used or value not in (":",";"):continue
                if any(abs(r.y0-detected[j][1].y0)<max(5,detected[j][1].height*.6)
                       and 0<=r.x0-detected[j][1].x1<=max(8,detected[j][1].height*.7) for j in found):
                    found.append(k);used.add(k)
        if not found or weight<max(1,sum(map(len,expected))*.63):
            if b.get("keep"):
                used.difference_update(found);matches[i]=[];continue
            raise ValueError(f"slide_geometry_missing_b{i+1}")
        matches[i]=found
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
    return results,used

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
