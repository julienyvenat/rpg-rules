"""Immutable structured snapshots. No rule text parsing or executable formulas."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Column, JSON
from sqlmodel import SQLModel, Field as SQLField

EDITION='dnd5e-srd-5.2.1'
MAX_BYTES=2*1024*1024
KINDS={'class','subclass','species','background','feat','equipment','spell','condition'}


class MechanicsSnapshot(SQLModel,table=True):
    edition_id: str = SQLField(primary_key=True)
    version: str = SQLField(primary_key=True)
    sha256: str
    payload: dict = SQLField(sa_column=Column(JSON,nullable=False))


class Catalog(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    schema_version: Literal['1']
    edition_id: str
    version: str = Field(pattern=r'^\d+\.\d+\.\d+$')
    sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    source_hashes: dict[Literal['en','fr'],str]
    capabilities: dict[str,bool]
    mechanics: dict
    labels: dict[str,dict[Literal['en','fr'],str|None]]
    pages: dict[str,dict[Literal['en','fr'],int|None]]


def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()


def content_hash(catalog):
    return hashlib.sha256(canonical({k:catalog[k] for k in ('schema_version','edition_id','version','source_hashes','capabilities','mechanics')})).hexdigest()


def validate_catalog(value, edition_id):
    catalog=Catalog.model_validate(value).model_dump()
    if catalog['edition_id']!=edition_id or content_hash(catalog)!=catalog['sha256'] or len(canonical(catalog))>MAX_BYTES:
        raise ValueError('Invalid mechanics snapshot')
    return catalog


def load_snapshot(path:Path,edition_id):
    if not path.is_file():
        return None
    with path.open('rb') as file:
        raw=file.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:
        raise ValueError('Oversized mechanics snapshot')
    payload=validate_catalog(json.loads(raw),edition_id)
    return MechanicsSnapshot(edition_id=edition_id,version=payload['version'],sha256=payload['sha256'],payload=payload)


def require_capability(catalog, capability):
    if catalog['capabilities'].get(capability) is not True:
        raise ValueError('Unsupported mechanics capability')


class CatalogView(Catalog):
    labels: dict[str,str|None]
    pages: dict[str,int|None]


class MechanicsResponse(BaseModel):
    data: CatalogView
    lang: Literal['en','fr']
    license: str
    attribution: str
