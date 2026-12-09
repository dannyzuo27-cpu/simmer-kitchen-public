"""Shared conservative ingredient screening for nutrition recommendations."""
import json
import re
from pathlib import Path
RULES=json.loads((Path(__file__).resolve().parents[1]/'schema/dietary-rules.json').read_text())


def texts(value):
    if isinstance(value,str):return [value]
    if isinstance(value,dict):return [s for v in value.values() for s in texts(v)]
    if isinstance(value,list):return [s for v in value for s in texts(v)]
    return []


def matches(text,term):
    return bool(re.search(r'(?<![a-z])'+re.escape(term)+r's?(?![a-z])',text,re.I)) if re.search('[a-z]',term,re.I) else term in text


def conflicts(recipe,restrictions):
    values=texts(recipe.get('title'))+[s for i in recipe.get('ingredients') or [] for s in texts(i.get('name'))+texts(i.get('id'))]
    hits={g:any(matches(v,t) for v in values for t in terms) for g,terms in RULES['groups'].items()}
    parts=[p.strip().lower() for value in texts(restrictions) for p in re.split(r'[;,，；、\n()（）/]+|\s+(?:and|&)\s+',value,flags=re.I) if p.strip()]
    for restriction in parts:
        keys=[k for k,aliases in RULES['aliases'].items() if restriction in aliases]
        if not keys:return True  # Unrecognized restrictions cannot be certified safe.
        for key in keys:
            if any(hits[g] for g in RULES['forbidden'][key]):return True
            if key=='kosher' and hits['dairy'] and (hits['meat'] or hits['pork']):return True
    return False
