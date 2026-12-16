"""Generate the fictional 100-lead + EP reference without any project data."""
from pathlib import Path
from reportlab.pdfgen.canvas import Canvas

CASE = Path(__file__).resolve().parent
DIMS = dict(Lmin=15.8,Lmax=16.2,Smin=14.1,Smax=14.3,Wmin=.17,Wmax=.23,
            pitch=.5,EPx=6,EPy=6,decouple_mm=1.6,diff_ohm=90,thermal_vias=9)


def draw(path):
    c = Canvas(str(path), pagesize=(612,792), invariant=1)
    c.setTitle("DEMO101 | S11 synthetic reference")
    c.setAuthor("EDA test")
    def head(title, page):
        c.setFillColorRGB(.03,.2,.32)
        c.rect(0,709,612,83,fill=1,stroke=0)
        c.setFillColorRGB(1,1,1)
        c.setFont("Helvetica-Bold",18)
        c.drawString(34,750,title)
        c.setFont("Helvetica",10)
        c.drawString(34,729,"DEMO101   /   Rev A     +     Fictional device for software testing only")
        c.setFillColorRGB(.03,.2,.32)
        c.drawRightString(579,24,f"LIBRARY TEST    /    {page}   OF   4")

    def table(data, widths):
        x,y=32,686
        c.setLineWidth(.45)
        for i,row in enumerate(data):
            c.setFillColorRGB(*((.76,.88,.91) if not i else ((.93,.96,.98) if i%2 else (1,1,1))))
            c.rect(x,y-18,sum(widths),18,fill=1,stroke=0)
            c.setFillColorRGB(.02,.14,.21)
            c.setFont("Helvetica-Bold" if not i else "Helvetica",8)
            left=x
            for width,text in zip(widths,row):
                c.rect(left,y-18,width,18)
                c.drawString(left+3,y-12,str(text))
                left+=width
            y-=18

    for page in range(1,4):
        head("Pin assignment and alternate functions",page)
        data=[["Pin","Name","Type","Group","Default","AF0","AF1","Remap","Side","Index"]]
        for n in range(1+(page-1)*34,min(page*34+1,102)):
            side = "LBRT"[(n-1)//25] if n<=100 else "EP"
            pos = (n-1)%25
            if n==101 or pos==0:
                fields=["EP" if n==101 else "VDD"+str(n),"power_in","POWER","fixed","-","-","none"]
            elif pos==1:
                fields=["AIN"+str(n),"input","ANALOG","ADC","-","-","none"]
            else:
                fields=["P"+str(n),"bidirectional","IO","GPIO","UART"+str(n),"TIM"+str(n),"MAP=1"]
            data.append([n,*fields,side,pos])
        table(data,[33,49,77,57,55,53,46,70,52,56])
        c.showPage()
    head("Mechanical data and design limits",4)
    table([["Key","Value"]]+list(DIMS.items()),[108,60])
    c.setFont("Helvetica-Bold",11)
    c.drawString(247,664,"Top view    /    25 leads per edge")
    c.setLineWidth(1)
    c.rect(278,382,218,218)
    c.setFillColorRGB(.8,.9,.91)
    c.rect(340,444,94,94,fill=1)
    c.setFillColorRGB(.04,.16,.23)
    c.circle(292,586,4,fill=1)
    c.drawCentredString(387,490,"EP 101")
    c.setLineWidth(.5)
    for n in range(25):
        v=96-8*n
        for x,y,w,h in [(259,491+v-2,19,4),(387-v-2,363,4,19),(496,491-v-2,19,4),(387+v-2,600,4,19)]:
            c.rect(x,y,w,h,fill=1)
    c.setFont("Helvetica",9)
    for x,y,t in [(246,584,"1"),(242,391,"25"),(286,350,"26"),(477,350,"50"),(520,391,"51"),
                  (520,584,"75"),(477,628,"76"),(284,628,"100")]:
        c.drawString(x,y,t)
    c.setFont("Helvetica-Bold",12)
    c.drawString(32,290,"Dimension key")
    c.setFont("Helvetica",10)
    for j,line in enumerate(["L and S = outside and inside lead spans on both axes. W = lead width.",
            "Dimensions in mm. All ordinals start at zero on each side. Pin 1 is at upper left.",
            "EP 101 uses nine filled, capped vias. Differential target in ohms.",
            "MAP=1 selects AF1. Default assignment is listed independently.",
            "Illustration only. Never use these values as a fabrication specification."]):
        c.drawString(32,265-20*j,line)
    c.showPage()
    c.save()


if __name__ == "__main__":
    folder=CASE/"output/pdf"
    folder.mkdir(parents=True,exist_ok=True)
    draw(folder/"Demo101.pdf")
