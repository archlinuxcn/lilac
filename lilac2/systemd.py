import os
import subprocess
from typing import Generator, Any, Optional
import select
import time
import logging
import threading
import tempfile
import contextlib

from .typing import Cmd, RUsage, PathLike

logger = logging.getLogger(__name__)

_available = None
_check_lock = threading.Lock()

def available(worker_no: Optional[int] = None) -> bool | dict[str, bool]:
  global _available

  with _check_lock:
    if _available is None:
      _available = _check_availability(worker_no)
      logger.debug('systemd availability: %s', _available)
  return _available

def _cgroup_memory_usage(cgroup: str) -> int:
  mem_file = f'/sys/fs/cgroup{cgroup}/memory.peak'
  with open(mem_file) as f:
    return int(f.read().rstrip())

def _cgroup_cpu_usage(cgroup: str) -> int:
  cpu_file = f'/sys/fs/cgroup{cgroup}/cpu.stat'
  with open(cpu_file) as f:
    for l in f:
      if l.startswith('usage_usec '):
        return int(l.split()[1]) * 1000
  return 0

def _check_availability(worker_no: Optional[int]) -> bool | dict[str, bool]:
  if 'DBUS_SESSION_BUS_ADDRESS' not in os.environ:
    dbus = f'/run/user/{os.getuid()}/bus'
    if not os.path.exists(dbus):
      return False
    os.environ['DBUS_SESSION_BUS_ADDRESS'] = f'unix:path={dbus}'

  if worker_no is None:
    unit_name = 'lilac-check'
  else:
    unit_name = f'lilac-check-{worker_no}'

  p = subprocess.run([
    'systemd-run', '--quiet', '--user',
    '--remain-after-exit', '-u', unit_name, 'true',
  ])
  if p.returncode != 0:
    return False

  try:
    while True:
      ps: dict[str, Optional[int]] = {
        'CPUUsageNSec': None,
        'MemoryPeak': None,
        'MainPID': None,
      }
      _read_service_int_properties(unit_name, ps)
      if ps['MainPID'] != 0:
        time.sleep(0.01)
        continue

      ret = {}
      for k, v in ps.items():
        ret[k] = v is not None

      return ret
  finally:
    subprocess.run(['systemctl', '--user', 'stop', '--quiet', unit_name])

def _read_service_int_properties(name: str, properties: dict[str, Optional[int]]) -> None:
  cmd = [
    'systemctl', '--user', 'show', f'{name}.service',
  ] + [f'--property={k}' for k in properties]

  out = subprocess.check_output(cmd, text=True)
  for l in out.splitlines():
    k, v = l.split('=', 1)
    if k in properties:
      try:
        properties[k] = int(v)
      except ValueError:
        # [not set]
        pass

@contextlib.contextmanager
def start_cmd(
  name: str, cmd: Cmd,
  setenv: dict[str, str] = {},
  input: bytes = b'',
  logfile: Optional[PathLike] = None,
  **kwargs: Any, # can't use P.kwargs here because there is no place for P.args
) -> Generator[None, None, None]:
  if logfile is None:
    pid = os.getpid()
    output = f'/proc/{pid}/fd/1'
  else:
    output = str(logfile)

  # don't use --collect here because it will be immediately collected when
  # failed
  cmd_s: Cmd = [
    'systemd-run', '--quiet', '--user', '--remain-after-exit',
    '-u', name,
    '-p', 'CPUWeight=100', '-p', 'KillMode=process',
    '-p', 'KillSignal=INT',
    '-p', f'StandardOutput=append:{output}',
    '-p', f'StandardError=append:{output}',
  ]

  if cwd := kwargs.pop('cwd', None):
    cmd_s += [f'--working-directory={str(cwd)}'] # type: ignore

  if input:
    fd, inputpath = tempfile.mkstemp(prefix='input-', suffix='.lilac')
    os.write(fd, input)
    os.close(fd)
    cmd_s += ['-p', f'StandardInput=file:{inputpath}'] # type: ignore

  cmd_setenv = [f'--setenv={k}={v}' for k, v in setenv.items()]
  cmd_s = cmd_s + cmd_setenv + ['--'] + cmd # type: ignore
  logger.debug('running %s', subprocess.list2cmdline(cmd_s))
  subprocess.check_call(cmd_s, **kwargs)

  try:
    yield
  finally:
    if input:
      try:
        os.unlink(inputpath)
      except Exception as e:
        logger.warning(
          'error deleting worker input file %s: %r', inputpath, e)

def _get_service_info(name: str) -> tuple[int, str, str]:
  '''return pid and control group path'''
  out = subprocess.check_output([
    'systemctl', '--user', 'show', f'{name}.service',
    '--property=MainPID',
    '--property=ControlGroup',
    '--property=SubState',
  ], text=True)
  pid = 0
  cgroup = ''
  state = ''
  for l in out.splitlines():
    k, v = l.split('=', 1)
    if k == 'MainPID':
      pid = int(v)
    elif k == 'ControlGroup':
      cgroup = v
    elif k == 'SubState':
      state = v
  return pid, cgroup, state

def _poll_cmd(pid: int) -> Generator[None, None, None]:
  try:
    pidfd = os.pidfd_open(pid)
  except OSError as e:
    if e.errno == 22:
      return
    raise

  poll = select.poll()
  poll.register(pidfd, select.POLLIN)

  try:
    while True:
      ret = poll.poll(1_000)
      if ret:
        logger.debug('worker exited')
        return
      yield
  except KeyboardInterrupt:
    # give up the service and continue
    pass
  finally:
    os.close(pidfd)

def poll_rusage(
  name: str,
  deadline: float,
  worker_no: Optional[int] = None,
) -> tuple[RUsage, bool]:
  '''worker_no: for remote.runner and used to make check unit name unique'''
  timedout = False
  done_state = ['exited', 'failed']

  try:
    cgroup = ''
    time_start = time.monotonic()
    while True:
      pid, cgroup, state = _get_service_info(name)
      if (not pid or not cgroup) and state not in done_state:
        if time.monotonic() - time_start > 60:
          logger.error('%s.service not started in 60s, giving up.', name)
          raise Exception('systemd error: service not started in 60s')
        logger.debug('%s.service state: %s, waiting for it to start', name, state)
        time.sleep(0.1)
      else:
        break

    if state in done_state:
      logger.warning('%s.service already finished: %s', name, state)
      return RUsage(0, 0), False

    nsec = 0
    mem_max = 0
    availability = available(worker_no)
    assert isinstance(availability, dict)
    logger.debug('%s.service waiting it to finish', name)
    for _ in _poll_cmd(pid):
      if not availability['CPUUsageNSec']:
        nsec = _cgroup_cpu_usage(cgroup)
      if not availability['MemoryPeak']:
        mem_max = _cgroup_memory_usage(cgroup)
      if time.time() > deadline:
        timedout = True
        break

    # systemd will remove the cgroup as soon as the process exits
    # instead of racing with systemd, we just ask it for the data
    ps: dict[str, Optional[int]] = {
      'CPUUsageNSec': None,
      'MemoryPeak': None,
    }
    _read_service_int_properties(name, ps)
    if n := ps['CPUUsageNSec']:
      nsec = n
    if n := ps['MemoryPeak']:
      mem_max = n

  finally:
    logger.debug('stopping worker service')
    # stop whatever may be running (even from a previous batch)
    subprocess.run(['systemctl', '--user', 'stop', '--quiet', name])
    if cgroup:
      # if we actually got the cgroup (i.e. service was started when we looked)
      wait_cgroup_empty(cgroup, name)

    p = subprocess.run(['systemctl', '--user', 'is-failed', '--quiet', name])
    if p.returncode == 0:
      subprocess.run(['systemctl', '--user', 'reset-failed', '--quiet', name])
  return RUsage(nsec / 1_000_000_000, mem_max), timedout

def wait_cgroup_empty(cgroup: str, name: str) -> None:
  try:
    f = open(f'/sys/fs/cgroup/{cgroup}/cgroup.events')
    f.read()
  except FileNotFoundError:
    return

  poll = select.poll()
  poll.register(f, select.POLLPRI)

  timeout = 10
  killed = False
  while True:
    logger.warning('waiting %s to become empty...', cgroup)
    if not poll.poll(timeout * 1000):
      if not killed:
        logger.warning('killing %s.', name)
        subprocess.run(['systemctl', '--user', 'kill', name])
        timeout = 20
        killed = True
      else:
        logger.warning('killing %s with SIGKILL.', name)
        subprocess.run(['systemctl', '--user', 'kill', '--signal=KILL', name])
    try:
      f.seek(0)
      for line in f:
        if line == 'populated 0\n':
          f.close()
          return
    except OSError: # no such device
      f.close()
      return

