"""Conservative grouping of nearby source drawing paths for bilingual layout."""
import math
import pymupdf as pdf


def diagram_regions(page, existing=()):
    """Find small connected groups of diagonal/curved strokes and nearby labels."""
    if page.rotation:
        return []
    bounds=page.rect
    paths=[]
    for drawing in page.get_drawings():
        r=(pdf.Rect(drawing["rect"])+pdf.Rect(-.6,-.6,.6,.6)) & bounds
        if r.is_empty or r.width>bounds.width*.62 or r.height>bounds.height*.32:
            continue
        diagonal=0
        for item in drawing["items"]:
            if item[0] in ("c","qu"):
                diagonal+=1
            elif item[0]=="l":
                a,b=item[1:3]
                if abs(a.x-b.x)>.8 and abs(a.y-b.y)>.8:
                    diagonal+=1
        paths.append((r,diagonal))
    if len(paths)>1800:
        return []
    parent=list(range(len(paths)))
    def root(i):
        while parent[i]!=i:
            parent[i]=parent[parent[i]]
            i=parent[i]
        return i
    cells={}
    for i,(r,_) in enumerate(paths):
        expanded=r+pdf.Rect(-5,-5,5,5)
        keys=[(x,y) for x in range(math.floor(expanded.x0/20),math.floor(expanded.x1/20)+1)
                    for y in range(math.floor(expanded.y0/20),math.floor(expanded.y1/20)+1)]
        nearby=set(j for k in keys for j in cells.get(k,()))
        for j in nearby:
            if expanded.intersects(paths[j][0]+pdf.Rect(-5,-5,5,5)):
                parent[root(i)]=root(j)
        for key in keys:
            cells.setdefault(key,[]).append(i)
    groups={}
    for i,(r,n) in enumerate(paths):
        key=root(i)
        if key not in groups:
            groups[key]=[pdf.Rect(r),n]
        else:
            groups[key][0]|=r
            groups[key][1]+=n
    lines=[]
    for block in page.get_text("dict",flags=pdf.TEXTFLAGS_TEXT)["blocks"]:
        for line in block.get("lines",()):
            text="".join(s["text"] for s in line["spans"]).strip()
            if text:
                lines.append((pdf.Rect(line["bbox"]),text))
    out=[]
    for r,n in groups.values():
        if n<3 or r.width<16 or r.height<10 or r.get_area()>bounds.get_area()*.22:
            continue
        # Include nearby short atom/axis labels, but never absorb prose.
        for _ in range(2):
            enlarged=pdf.Rect(r)
            near=r+pdf.Rect(-7,-7,7,7)
            for box,text in lines:
                if len(text.split())<=6 and len(text)<=55 and near.intersects(box):
                    enlarged|=box
            r=enlarged
        r=(r+pdf.Rect(-2,-2,2,2)) & bounds
        if r.width>bounds.width*.85 or r.height>bounds.height*.36:
            continue
        if any(len(t.split())>6 and (r&b).get_area()>.12*b.get_area()
               for b,t in lines if b.get_area()>0):
            continue
        if any((r&q).get_area()>.1*min(r.get_area(),q.get_area()) for q in (*existing,*out)):
            continue
        out.append(r)
    return sorted(out,key=lambda r:(r.y0,r.x0))
