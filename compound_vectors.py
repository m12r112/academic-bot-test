"""Find compound vector artwork for local PDF placement, without changing model IDs."""
import math
import pymupdf as pdf


def _joined(intervals,gap=5):
    out=[]
    for a,b in sorted(intervals):
        if out and a<=out[-1][1]+gap:
            out[-1]=(out[-1][0],max(out[-1][1],b))
        else:
            out.append((a,b))
    return out


def compound_regions(page, existing=()):
    """Group fragmented frames and nearby molecular strokes with their labels."""
    if page.rotation:
        return []
    bounds=page.rect
    drawings=page.get_drawings()
    if len(drawings)>2200:
        return []
    horizontal={}
    vertical={}
    diagonals=[]
    def axis(a,b):
        dx,dy=abs(a.x-b.x),abs(a.y-b.y)
        if dy<=1 and dx>=1:
            horizontal.setdefault(round((a.y+b.y)/4)*2,[]).append((min(a.x,b.x),max(a.x,b.x)))
        elif dx<=1 and dy>=1:
            vertical.setdefault(round((a.x+b.x)/4)*2,[]).append((min(a.y,b.y),max(a.y,b.y)))
        elif dx>.8 and dy>.8:
            diagonals.append(pdf.Rect(min(a.x,b.x),min(a.y,b.y),max(a.x,b.x),max(a.y,b.y)))
    for drawing in drawings:
        for item in drawing["items"]:
            if item[0]=="l":
                axis(item[1],item[2])
            elif item[0]=="re":
                r=pdf.Rect(item[1])
                axis(r.tl,r.tr);axis(r.bl,r.br)
                axis(r.tl,r.bl);axis(r.tr,r.br)
            elif item[0] in ("c","qu"):
                r=pdf.Rect(drawing["rect"])
                if not r.is_empty:
                    diagonals.append(r)
    if len(diagonals)<3:
        return []
    hs=[(y,a,b) for y,parts in horizontal.items() for a,b in _joined(parts)
        if 50<=b-a<=bounds.width*.97]
    vs=[(x,a,b) for x,parts in vertical.items() for a,b in _joined(parts)
        if 20<=b-a<=bounds.height*.6]
    lines=[]
    for block in page.get_text("dict",flags=pdf.TEXTFLAGS_TEXT)["blocks"]:
        for line in block.get("lines",()):
            text="".join(s["text"] for s in line["spans"]).strip()
            if text:
                lines.append((pdf.Rect(line["bbox"]),text))
    candidates=[]
    # Reassemble a frame even when its sides consist of many short rectangles.
    for y,x0,x1 in hs:
        for yy,xx0,xx1 in hs:
            if not 22<=yy-y<=bounds.height*.60 or abs(x0-xx0)>5 or abs(x1-xx1)>5:
                continue
            if not all(any(abs(x-side)<=5 and a<=y+5 and b>=yy-5 for x,a,b in vs)
                       for side in (x0,x1)):
                continue
            r=pdf.Rect(min(x0,xx0),y,max(x1,xx1),yy)
            if sum(r.intersects(d) for d in diagonals)>=3:
                candidates.append(r)
    # Also group unframed, nearby diagonal/curved strokes.
    groups=[]
    for d in diagonals:
        if d.width>bounds.width*.85 or d.height>bounds.height*.5:
            continue
        r=d+pdf.Rect(-.5,-.5,.5,.5)
        members=1
        changed=True
        while changed:
            changed=False
            for k,(q,n) in enumerate(groups):
                if (r+pdf.Rect(-5,-5,5,5)).intersects(q):
                    r|=q
                    members+=n
                    groups.pop(k)
                    changed=True
                    break
        groups.append((r,members))
    candidates.extend(r for r,n in groups if n>=3 and r.width>=15 and r.height>=10)
    result=[]
    for r in sorted(candidates,key=lambda v:-v.get_area()):
        if r.is_empty:
            continue
        # Include nearby short atom labels, but avoid prose and neighbouring columns.
        for _ in range(2):
            near=r+pdf.Rect(-6,-6,6,6)
            enlarged=pdf.Rect(r)
            for box,text in lines:
                if len(text)<=50 and len(text.split())<=6 and near.intersects(box):
                    enlarged|=box
            r=enlarged
        r=(r+pdf.Rect(-2,-2,2,2))&bounds
        if r.is_empty or r.width>bounds.width*.98 or r.height>bounds.height*.62:
            continue
        if any(len(t.split())>8 and (r&b).get_area()>.12*b.get_area()
               for b,t in lines if b.get_area()>0):
            continue
        if any((r&q).get_area()>.1*min(r.get_area(),q.get_area()) for q in (*existing,*result)):
            continue
        result.append(r)
    return sorted(result,key=lambda r:(r.y0,r.x0))
