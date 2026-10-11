#!/usr/bin/env python3
"""Generate the versioned mechanics artifact offline; never print its body."""
import argparse
from pathlib import Path
from rpg_rules.core.database import DEFAULT_DATA
from rpg_rules.ingest.mechanics import CURRENT_VERSION, write_snapshot

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--edition-dir',type=Path,default=DEFAULT_DATA/'dnd5e/srd-5.2.1')
    parser.add_argument('--version',default=CURRENT_VERSION)
    args=parser.parse_args()
    print(write_snapshot(args.edition_dir,args.version))
