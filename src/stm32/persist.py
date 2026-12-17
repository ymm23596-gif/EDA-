"""Repair only the two-layer physical defaults left in a four-layer .epcb2 by 4.1.128.
Inputs are official CLI readbacks, not raw project index files.
"""
import json


def repair(original, verified):
    lines=original.splitlines(keepends=True)
    physical={}
    positions={}
    doc=None
    ticket=0
    for i,line in enumerate(lines):
        if not line.strip():continue
        h,b=line.split('||',1)
        h=json.loads(h)
        ticket=max(ticket,h.get('ticket',0))
        if h['type']=='DOCHEAD':
            doc=json.loads(b.rstrip('|\r\n'))['docType']
        if doc!='PCB' or h['type'] not in ('LAYER','LAYER_PHYS'):continue
        key=tuple(json.loads(h['id']))
        if key in positions:raise ValueError('duplicate layer')
        positions[key]=i
        if key[0]=='LAYER_PHYS':
            physical[key[1]]=json.loads(b.rstrip('|\r\n'))['thickness']
    if set(physical)!={1,2,3,4,5,6,7,8,361} or abs(physical[361]-59.449)>.001:
        raise ValueError('unexpected stack, do not overwrite')
    wanted={}
    for line in verified.splitlines():
        h,b=line.split('||',1)
        h=json.loads(h)
        if h['type'] in ('LAYER','LAYER_PHYS'):
            wanted[tuple(json.loads(h['id']))]=(h,json.loads(b.rstrip('|')))
    if abs(.0254*sum(b['thickness'] for (k,i),(h,b) in wanted.items() if k=='LAYER_PHYS')-1.6)>.001:
        raise ValueError('target thickness')
    for kind,ids in [('LAYER',[362,363]),('LAYER_PHYS',[15,362,16,363])]:
        idx=positions[kind,361]
        newline='\r\n' if lines[idx].endswith('\r\n') else '\n'
        if kind=='LAYER_PHYS':
            h,b=lines[idx].split('||',1)
            b=json.loads(b.rstrip('|\r\n'))
            b['thickness']=7.087
            lines[idx]=h+'||'+json.dumps(b,separators=(',',':'))+'|'+newline
        for i in ids:
            if (kind,i) in positions:raise ValueError('existing physical layer')
            h,b=wanted[kind,i]
            ticket+=1
            h['ticket']=ticket
            if kind=='LAYER_PHYS':b['zIndex']=1002+ids.index(i)
            lines[idx]+='||'.join(json.dumps(v,ensure_ascii=False,separators=(',',':')) for v in (h,b))+'|'+newline
    return ''.join(lines)
