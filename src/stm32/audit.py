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
    return dict(chip=chip,connectivity=net,drc=0,unrouted=0,segments=len(tracks),
                vias=len(vias),widths_mil=dict(Counter(b['width'] for b in tracks)),
                hse_total_mil=hse,hse_delta_mil=delta,planes=sorted(planes),
                per_net_vias=dict(sorted(Counter(b['netName'] for b in vias).items())))
