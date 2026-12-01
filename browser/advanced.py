# SPDX-License-Identifier: GPL-3.0-or-later
"""Advanced options are explicit, bounded and independent of machine settings."""
import math
from itertools import groupby
from geometry import scope

FLAGS = ('applyEffects','hiddenLines','detectDuplicates','removeDuplicates','join','simplify','groupPens','estimateTime')
MUTATIONS = ('applyEffects','hiddenLines','removeDuplicates','join','simplify','groupPens')


def options(value):
    if value is None:value={}
    if not isinstance(value,dict):raise ValueError('Invalid Advanced options.')
    out={}
    for key in FLAGS:
        out[key]=value.get(key,False)
        if type(out[key]) is not bool:raise ValueError(f'{key} must be on or off.')
    for key,default,low,high in [('joinTolerance',0,0,1),('simplifyTolerance',.05,.001,1),
                               ('drawSpeed',20,.1,1000),('travelSpeed',50,.1,1000),
                               ('liftSeconds',.5,0,60),('setupSeconds',0,0,3600),('timeFactor',1,.01,100)]:
        raw=value.get(key,default)
        if isinstance(raw,bool):raise ValueError(f'Invalid {key}.')
        out[key]=float(raw)
        if not math.isfinite(out[key]) or not low<=out[key]<=high:raise ValueError(f'{key} must be between {low} and {high}.')
    for key in ('layers','colors','layerOrder'):
        out[key]=value.get(key)
        if out[key] is not None and (not isinstance(out[key],list) or len(out[key])>2000 or any(not isinstance(x,str) for x in out[key]) or len(set(out[key]))!=len(out[key])):
            raise ValueError('Invalid layer/color selection or order.')
    return out


def changed(options):
    return any(options[k] for k in MUTATIONS) or any(options[k] is not None for k in ('layers','colors','layerOrder'))


def arrange(paths,options):
    result=list(paths)
    if options['layerOrder'] is not None:
        rank={key:i for i,key in enumerate(options['layerOrder'])}
        result.sort(key=lambda p:rank.get(scope(p)[0],len(rank)))
    if options['groupPens']:
        groups={}
        for p in result:groups.setdefault(scope(p),[]).append(p)
        result=[p for group in groups.values() for p in group]
    return result


def batches(paths):
    return [list(group) for _,group in groupby(paths,key=scope)]


def timing(options,draw,travel,strokes,passes):
    if not options['estimateTime']:return None
    drawing=draw/options['drawSpeed'];moving=travel/options['travelSpeed'];lifting=strokes*options['liftSeconds']
    raw=drawing+moving+lifting+options['setupSeconds']
    return {'seconds':raw*options['timeFactor'],'rawSeconds':raw,'factor':options['timeFactor'],
            'drawingSeconds':drawing,'travelSeconds':moving,'liftSeconds':lifting,
            'liftCycles':strokes,'penChanges':sum(a['color']!=b['color'] for a,b in zip(passes,passes[1:])),
            'note':'Model estimate; acceleration, feeding and manual pen-change time are not modeled. Speeds do not change machine settings.'}
