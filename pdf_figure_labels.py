"""Place Arabic figure labels near their source coordinates, retaining the native figure."""
from html import escape
import re
import pymupdf as pdf


def annotated_figure(source,rect,rows,archive,story_factory):
    """Return a PDF panel, or None when the model did not supply usable coordinates."""
    rect=pdf.Rect(rect)
    if not rows or len(rows)>40:
        return None
    labels=[]
    for row in rows:
        if not isinstance(row,dict):
            return None
        box,text=row.get("box"),row.get("text")
        if (not isinstance(box,list) or len(box)!=4 or
                any(type(v) is not int or not 0<=v<=1000 for v in box) or
                not isinstance(text,str) or len(text)>220 or not re.search(r"[\u0621-\u064a]",text)):
            return None
        r=pdf.Rect(box[0]*rect.width/1000,box[1]*rect.height/1000,
                   box[2]*rect.width/1000,box[3]*rect.height/1000)
        if r.is_empty or r.width<2 or r.height<2 or r.get_area()>.22*rect.get_area():
            return None
        labels.append((r,text.strip()))
    bounds=pdf.Rect(0,0,rect.width,rect.height)
    occupied=[r+pdf.Rect(-2,-2,2,2) for r,_ in labels]

    def markup(text):
        return '<p dir="rtl" style="font-size:13pt;text-align:right">'+escape(text)+"</p>"

    def depth(text,width):
        more,filled=story_factory(markup(text),archive).place(pdf.Rect(0,0,width,1600))
        return None if more else max(19,filled[3]+4)

    def clean(r):
        if not bounds.contains(r) or any(r.intersects(q) for q in occupied):
            return False
        clip=r+pdf.Rect(rect.x0,rect.y0,rect.x0,rect.y0)
        pix=source.get_pixmap(matrix=pdf.Matrix(1,1),clip=clip,colorspace=pdf.csRGB,alpha=False)
        data=pix.samples
        return bool(data) and all(max(data[k::3])-min(data[k::3])<=18
                                  and min(data[k::3])>=185 for k in range(3))

    direct=[]
    lanes=[[],[]]
    for anchor,text in labels:
        placed=False
        for width in (min(150,max(72,anchor.width*1.7)),100,125):
            h=depth(text,width)
            if not h:
                continue
            cx=(anchor.x0+anchor.x1)/2
            cy=(anchor.y0+anchor.y1)/2
            candidates=(pdf.Rect(cx-width/2,anchor.y1+3,cx+width/2,anchor.y1+3+h),
                        pdf.Rect(cx-width/2,anchor.y0-3-h,cx+width/2,anchor.y0-3),
                        pdf.Rect(anchor.x1+3,cy-h/2,anchor.x1+3+width,cy+h/2),
                        pdf.Rect(anchor.x0-3-width,cy-h/2,anchor.x0-3,cy+h/2))
            for candidate in candidates:
                if clean(candidate):
                    direct.append((candidate,text))
                    occupied.append(candidate+pdf.Rect(-2,-2,2,2))
                    placed=True
                    break
            if placed:
                break
        if not placed:
            side=0 if (anchor.x0+anchor.x1)/2<rect.width/2 else 1
            lanes[side].append((anchor,text))
    gutter=142 if any(lanes) else 0
    measured=[[],[]]
    for side,lane in enumerate(lanes):
        for anchor,text in sorted(lane,key=lambda row:row[0].y0):
            h=depth(text,gutter-16)
            if not h:
                return None
            measured[side].append((anchor,text,h))
    height=max(rect.height,24+max((sum(h+5 for _,_,h in lane) for lane in measured),default=0))
    top=(height-rect.height)/2
    shift=pdf.Rect(gutter,top,gutter,top)
    with pdf.open() as doc:
        page=doc.new_page(width=rect.width+2*gutter,height=height)
        page.show_pdf_page(bounds+shift,source.parent,source.number,clip=rect)
        for box,text in direct:
            spare,_=page.insert_htmlbox(box+shift,story_factory(markup(text),archive),scale_low=1)
            if spare<0:
                return None
        for side,lane in enumerate(measured):
            end=12
            remaining=sum(h+5 for _,_,h in lane)
            for anchor,text,h in lane:
                cy=top+(anchor.y0+anchor.y1)/2
                y=max(end,min(cy-h/2,height-12-remaining))
                remaining-=h+5
                end=y+h+5
                x=8 if side==0 else gutter+rect.width+8
                box=pdf.Rect(x,y,x+gutter-16,y+h)
                start=pdf.Point(box.x1 if side==0 else box.x0,(box.y0+box.y1)/2)
                tip=pdf.Point(gutter+(anchor.x0 if side==0 else anchor.x1),
                              top+(anchor.y0+anchor.y1)/2)
                page.draw_line(start,tip,color=(1,1,1),width=2.8,overlay=True)
                page.draw_line(start,tip,color=(.65,.08,.12),width=1,overlay=True)
                page.draw_circle(tip,1.7,color=(.65,.08,.12),fill=(.65,.08,.12))
                spare,_=page.insert_htmlbox(box,story_factory(markup(text),archive),scale_low=1)
                if spare<0:
                    return None
        return doc.tobytes(garbage=4,deflate=True)
