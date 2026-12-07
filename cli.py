import argparse
import getpass
import json
import os
from distributed import make_store, PostgresStore
p=argparse.ArgumentParser(); p.add_argument('--db',default=os.getenv('SEARCH_DB','search.db'))
s=p.add_subparsers(dest='action',required=True)
a=s.add_parser('sync'); a.add_argument('folder')
a=s.add_parser('provision'); a.add_argument('groups',nargs='+')
s.add_parser('revoke')
s.add_parser('rebuild')
if __name__=='__main__':
    args=p.parse_args(); db=make_store(args.db)
    if args.action=='sync': print(json.dumps(db.sync(args.folder)))
    elif args.action=='provision': db.provision(getpass.getpass('Token (at least 24 characters): '),args.groups)
    elif args.action=='rebuild':
        if not isinstance(db,PostgresStore): p.error('Rebuild requires SEARCH_POSTGRES_DSN')
        from api import model
        print(db.rebuild(lambda texts:model().encode(texts,normalize_embeddings=True)))
    else: db.revoke(getpass.getpass('Token: '))
