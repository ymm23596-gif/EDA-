"""Check the saved STM32 reference designs with their PCB tabs active."""
import argparse
import json
import subprocess
from pathlib import Path

from audit import inspect
from design import ROOT


def cli(*args):
    proc=subprocess.run(['lceda-pro',*args],capture_output=True,timeout=180)
    result=json.loads(proc.stdout.decode('utf-8-sig'))
    if not result.get('ok') or proc.returncode:
        raise RuntimeError(str(result.get('error',{}).get('code','CLI error')))
    return result['value']


def check(chip):
    title='STM32F103'+chip
    path=(ROOT/'projects'/title/title/(title+'.eprj3')).resolve(strict=True)
    sessions=[row for row in cli('session','list')
              if row.get('status')=='alive' and row.get('path') and Path(row['path']).resolve()==path]
    if len(sessions)!=1:
        raise ValueError(f'{title} 需要且只允许一个已打开的工程会话')
    readback=cli('invoke','--session',str(sessions[0]['sessionId']),'--timeout','150000',
                 '--code-file',str(Path(__file__).with_name('readback.js').resolve()))
    return inspect(chip,readback,finished=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('chip',choices=['C8T6','ZET6'])
    print(json.dumps(check(parser.parse_args().chip),ensure_ascii=False,indent=2))
