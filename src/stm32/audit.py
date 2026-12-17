"""Measure the active PCB snapshot obtained via sys_FileManager, never a project binary."""
from collections import Counter
import json
from math import hypot
from verify import verify


def objects(source):
    for row in source.splitlines():
        if not row.strip():
            continue
        head,raw=row.rstrip('|').split('||',1)
        yield json.loads(head)['type'],json.loads(raw)


def inspect(chip,readback,finished=False):
    net=verify(chip,readback['net'])
    records=list(objects(readback['src']))
    tracks=[b for k,b in records if k=='LINE']
    vias=[b for k,b in records if k=='VIA']
    hse={}
    for name in ['HSE_IN','HSE_OUT']:
        route=[b for b in tracks if b['netName']==name]
        if not route or any(b['layerId']!=1 for b in route) or any(v['netName']==name for v in vias):
            raise ValueError('HSE layers')
        hse[name]=round(sum(hypot(b['endX']-b['startX'],b['endY']-b['startY']) for b in route),3)
    delta=round(abs(hse['HSE_IN']-hse['HSE_OUT']),3)
    if delta>50 or any(not 6<=b['width']<=18 or b['layerId'] not in (1,2) for b in tracks):
        raise ValueError('layer / width / skew')
    if readback['drc']!=[] or readback['rats']['total']!=0:
        raise ValueError('native checks')
    planes={(b['layerId'],b['netName']) for k,b in records if k=='POUR'}
    if finished and planes!={(15,'GND'),(16,'3V3')}:
        raise ValueError(planes)
    physical={}
    if finished:
        layers=readback['stack']['layers']
        ids=[v['layerId'] for v in layers if v['kind']=='copper']
        total=round(sum(v['thickness'] or 0 for v in layers)*.0254,5)
        if ids!=[1,15,16,2] or abs(total-1.6)>.001:
            raise ValueError(('stack drift',ids,total))
        holes=[v for k,v in records if k=='PAD' and v.get('plated') is False
               and abs(v['hole']['width']*.0254-3.2)<.001]
        silk=sum(1 for k,b in records if k=='STRING' and b['layerId']==3)
        filled=sum(1 for k,b in records if k=='POURED' and b['pourFill'])
        if len(holes)!=4 or filled!=2 or silk!=(58 if chip=='C8T6' else 138):
            raise ValueError('missing mounting holes, silk or copper')
        colors=[b['boardColor'] for k,b in records if k=='D3_ATTRIBUTE']
        outlines=[b['path'] for k,b in records if k=='POLY' and b['layerId']==11 and b['locked']]
        expected=[65,45] if chip=='C8T6' else [105,94]
        if (colors!=['green'] or len(outlines)!=1 or outlines[0][0]!='R'
                or [round(q*.0254,3) for q in outlines[0][3:5]]!=expected):
            raise ValueError('board mask or outline mismatch')
        physical=dict(mask=colors[0],outline_mm=expected,copper=ids,thickness_including_mask_mm=total,holes=len(holes),
                      rebuilt_planes=filled,silk_labels=silk)
    return dict(physical=physical,chip=chip,connectivity=net,drc=0,unrouted=0,segments=len(tracks),
                vias=len(vias),widths_mil=dict(Counter(b['width'] for b in tracks)),
                hse_total_mil=hse,hse_delta_mil=delta,planes=sorted(planes),
                per_net_vias=dict(sorted(Counter(b['netName'] for b in vias).items())))
