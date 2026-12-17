"""Readback geometry plot, not a manufacturing layer or screenshot."""
from PIL import Image,ImageDraw,ImageFont
from audit import objects
from layout import layout
from legend import box


def plot(n,t,pads,px):
    cfg=layout(n)
    w,h=cfg['w'],cfg['h']
    a=px*.0254
    bg='#102635'
    im=Image.new('RGB',((w+2)*px,(h+2)*px),bg)
    d=ImageDraw.Draw(im)
    def xy(x,y):
        return round(px+a*x),round((h+1)*px-a*y)
    d.rounded_rectangle((px,px,(w+1)*px,(h+1)*px),radius=2*px,fill='#085147',outline='#60b798',width=2)
    obs=list(objects(t['src']))
    for layer in (2,1):
        for k,b in obs:
            if k!='LINE' or b['layerId']!=layer:continue
            color=('#3883a3' if layer==2 else '#3aa985')
            if b['netName'].startswith('HSE'):color='#ffe699'
            d.line([xy(b['startX'],b['startY']),xy(b['endX'],b['endY'])],fill=color,width=max(1,round(a*b['width'])))
    for k,b in obs:
        if k not in ['VIA','PAD']:continue
        x,y=xy(b['centerX'],b['centerY'])
        r=round(a*b.get('viaDiameter',126)/2)
        d.ellipse((x-r,y-r,x+r,y+r),fill=bg,outline='#7db8a6',width=max(1,px//8))
    for key,pp in pads.items():
        for p in pp:
            l,b,r,u=box(p)
            x,y=xy(p[2],p[3])
            corners=(round(px*(1+l)),round(px*(h+1-u)),round(px*(1+r)),round(px*(h+1-b)))
            fun=d.ellipse if p[5][0]=='ELLIPSE' else d.rectangle
            fun(corners,fill='#f0c684')
            if p[6]==12:
                rad=round(.41*px)
                d.ellipse((x-rad,y-rad,x+rad,y+rad),fill=bg)
    for k,b in obs:
        if k=='ATTR' and b['key']=='Designator' and b['valueVisible']:
            label=b['value']
        elif k=='STRING' and b['layerId']==3:label=b['text']
        else:continue
        x,y=xy(b['x'],b['y'])
        height=round(a*b['fontSize'])
        f=ImageFont.truetype('consolab.ttf',height*2)
        mask=Image.new('L',(len(label)*height*2,3*height))
        ImageDraw.Draw(mask).text((0,0),label,fill=255,font=f,anchor='lt')
        mask=mask.crop(mask.getbbox()).resize((round(height*.64*len(label)),height))
        if b['angle']==90:
            mask=mask.transpose(Image.Transpose.ROTATE_90)
            x-=mask.width
        im.paste('#ffffff',(x,y-mask.height,x+mask.width,y),mask)
    return im
