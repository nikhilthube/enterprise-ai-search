import argparse
import getpass
import json
import os
from search import Store
p=argparse.ArgumentParser(); p.add_argument('--db',default=os.getenv('SEARCH_DB','search.db'))
s=p.add_subparsers(dest='action',required=True)
a=s.add_parser('sync'); a.add_argument('folder')
a=s.add_parser('provision'); a.add_argument('groups',nargs='+')
s.add_parser('revoke')
if __name__=='__main__':
    args=p.parse_args(); db=Store(args.db)
    if args.action=='sync': print(json.dumps(db.sync(args.folder)))
    elif args.action=='provision': db.provision(getpass.getpass('Token (at least 24 characters): '),args.groups)
    else: db.revoke(getpass.getpass('Token: '))
