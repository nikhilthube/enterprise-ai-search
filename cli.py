import argparse
import getpass
import json
import os
from distributed import make_store, PostgresStore
p=argparse.ArgumentParser(); p.add_argument('--db',default=os.getenv('SEARCH_DB','search.db'))
s=p.add_subparsers(dest='action',required=True)
a=s.add_parser('sync'); a.add_argument('folder')
a=s.add_parser('provision'); a.add_argument('groups',nargs='+'); a.add_argument('--ttl-hours',type=int,default=24*30)
s.add_parser('revoke')
s.add_parser('rebuild')
s.add_parser('refresh')
s.add_parser('index-status'); s.add_parser('index-retry')
a=s.add_parser('worker'); a.add_argument('--folder'); a.add_argument('--interval',type=int,default=15); a.add_argument('--once',action='store_true')
a=s.add_parser('audit'); a.add_argument('--limit',type=int,default=50)
a=s.add_parser('prune'); a.add_argument('generations',nargs='+'); a.add_argument('--apply',action='store_true')
if __name__=='__main__':
    args=p.parse_args(); db=make_store(args.db)
    if args.action=='sync': print(json.dumps(db.sync(args.folder)))
    elif args.action=='provision': db.provision(getpass.getpass('Token (at least 24 characters): '),args.groups,ttl_seconds=args.ttl_hours*3600)
    elif args.action=='rebuild':
        if not isinstance(db,PostgresStore): p.error('Rebuild requires SEARCH_POSTGRES_DSN')
        from api import model
        print(db.rebuild(lambda texts:model().encode(texts,normalize_embeddings=True)))
    elif args.action=='refresh':
        if not isinstance(db,PostgresStore): p.error('Refresh requires SEARCH_POSTGRES_DSN')
        from api import model
        print(json.dumps(db.refresh(lambda texts:model().encode(texts,normalize_embeddings=True)),indent=2))
    elif args.action=='audit':
        print(json.dumps(db.audit_events(args.limit),indent=2))
    elif args.action in ('worker','index-status','index-retry'):
        if not isinstance(db,PostgresStore): p.error('Index worker requires SEARCH_POSTGRES_DSN')
        from index_worker import status, reset, work
        if args.action=='index-status': print(json.dumps(status(db),indent=2))
        elif args.action=='index-retry': reset(db)
        else:
            from api import model
            work(db,lambda texts:model().encode(texts,normalize_embeddings=True),args.interval,args.folder,args.once)
    elif args.action=='prune':
        if not isinstance(db,PostgresStore): p.error('Prune requires SEARCH_POSTGRES_DSN')
        print(json.dumps(db.prune(args.generations,apply=args.apply),indent=2))
    else: db.revoke(getpass.getpass('Token: '))
