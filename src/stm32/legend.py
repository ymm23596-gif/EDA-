"""Compute silk labels from actual pad locations and pin nets read back via CLI."""
from layout import layout


def box(p):
    _,_,x,y,angle,(kind,w,h,*_),layer = p
    # Some through-hole widths arrive in mm while heights are in mil.
    if layer==12 and w<5:
        w/=0.0254
    if round(angle/90)%2:
        w,h=h,w
    return tuple(c*.0254 for c in [x-w/2,y-h/2,x+w/2,y+h/2])


def legend(chip,pads):
    cfg=layout(chip)
    w,h=cfg['w'],cfg['h']
    large=chip=='ZET6'
    busy=[]
    labels=[]
    refs={}
    for x in (4,w-4):
        for y in (4,h-4):
            busy.append((x-3,y-3,x+3,y+3))
    bounds={}
    for ref,pp in pads.items():
        a,b,c,d=zip(*(box(p) for p in pp))
        x1,y1,x2,y2=min(a),min(b),max(c),max(d)
        if ref=='J1':
            if large:y1=0
            else:x1=0
        margin=.48 if ref.startswith(('J','SW','U')) else .26
        bounds[ref]=(x1-margin,y1-margin,x2+margin,y2+margin)
        busy.append(bounds[ref])

    def reserve(text,x,y,angle=0,size=48,ref=False):
        height=size*.0254
        width=(.705*len(text)+.05)*height
        l,b=(x-height if angle else x),y
        r,t=(x if angle else x+width),y+(width if angle else height)
        if min(l,b,w-r,h-t)<.48 or any(
            l<xx+.22 and r>u-.22 and b<yy+.22 and t>v-.22 for u,v,xx,yy in busy):
            return False
        busy.append((l,b,r,t))
        item=[text,round(x/.0254,3),round(y/.0254,3),angle,size]
        if ref:refs[text]=item
        else:labels.append(item)
        return True

    def near(text,x,y,ref=False,size=48):
        length=.705*size*.0254*len(text)
        for radius in range(41):
            for u,v in [(i,j) for i in range(-radius,radius+1) for j in range(-radius,radius+1)
                        if max(abs(i),abs(j))==radius]:
                if reserve(text,x+u*.4-length/2,y+v*.4-.61,0,size,ref):return
        raise ValueError(text)

    for key, pp in pads.items():
        if not key.startswith('J') or key=='J1':continue
        for num,net,x,y,*_ in pp:
            x*=.0254;y*=.0254
            label={'GND':'G','3V3':'3V3','NRST':'RST','PA13':'IO','PA14':'CK',
                   'PA9':'TX','PA10':'RX'}.get(net,net.removeprefix('P'))
            length=(.705*len(label)+.05)*48*.0254
            if key=='J3' and not large:ok=reserve(label,x+1.9,y-.61)
            elif key in ('J2','J3'):ok=reserve(label,x+.61,y-1.9-length,90)
            elif x<6 and min(y,h-y)<11:ok=reserve(label,x-1.85-length,y-.61)
            elif x>w-6 and min(y,h-y)<11:ok=reserve(label,x+1.85,y-.61)
            elif x<6:ok=reserve(label,x+1.9,y-.61)
            elif x>w-6:ok=reserve(label,x-1.9-length,y-.61)
            elif y<h/2:ok=reserve(label,x+.61,y+1.9,90)
            else:ok=reserve(label,x+.61,y-1.9-length,90)
            if not ok and y<6:ok=reserve(label,x+.61,.65,90)
            if not ok:raise ValueError((key,num,net))
    near('STM32F103'+chip,52.5 if large else 29,71 if large else 34,size=74 if large else 56)
    near('V1.0',52.5 if large else 30,67 if large else 31.6)
    for key,text in [('SW1','RST'),('SW2','BOOT'),('SW3','KEY'),('D3','PB0'),
                     ('J2','SWD'),('J3','UART'),('J1','5V')]:
        x,y,_=cfg['places'][key]
        near(text,x,bounds[key][3]+1)
    for key in sorted(pads,key=lambda k:(not k.startswith('C'),-len(k),k)):
        x,y,_=cfg['places'][key]
        if key.startswith('J') and int(key[1:])>=4:
            x,y=[p*.0254 for p in next(v for v in pads[key] if v[0]=='1')[2:4]]
        if not large and key in ['J4','J5']:
            x,y=(5,8.5) if key=='J4' else (60,36.5)
        if not large and key=='SW1':x,y=53,10
        if not large and key=='J2':x,y=40.5,34
        if not large and key=='J1':x,y=2.8,16
        near(key,x,y,True)
    return {'labels':labels,'refs':refs}
