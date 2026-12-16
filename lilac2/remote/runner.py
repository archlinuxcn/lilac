import sys
import json
import logging
import tempfile
import os

from .. import systemd
from ..vendor.nicelogger import enable_pretty_logging

logger = logging.getLogger(__name__)

def main() -> None:
  enable_pretty_logging('DEBUG')

  input = json.load(sys.stdin)
  logger.debug('[remote.runner] got input: %r', input)

  name = input.pop('name')
  deadline = input.pop('deadline')
  myresultpath = input.pop('result')
  worker_no = input['worker_no']

  cmd = [
    sys.executable,
    '-Xno_debug_ranges', # save space
    '-P', # don't prepend cwd to sys.path where unexpected directories may exist
    '-m', 'lilac2.worker',
  ] + sys.argv[1:]

  with tempfile.NamedTemporaryFile(
    prefix='remoterunner-', suffix='.lilac', delete_on_close = False,
  ) as f:
    input['result'] = f.name

    setenv = input.pop('setenv')
    if v := os.environ.get('MAKEFLAGS'):
      setenv['MAKEFLAGS'] = v
    else:
      cores = os.process_cpu_count()
      if cores is not None:
        setenv['MAKEFLAGS'] = '-j{0}'.format(cores)

    with systemd.start_cmd(
      name,
      cmd,
      cwd = input.pop('pkgdir'),
      setenv = setenv,
      input = json.dumps(input).encode(),
    ):
      rusage, _ = systemd.poll_rusage(name, deadline, worker_no=worker_no)

    f.seek(0)
    r = json.load(f)
    r['rusage'] = rusage

  with open(myresultpath, 'w') as f2:
    json.dump(r, f2)

if __name__ == '__main__':
  main()
