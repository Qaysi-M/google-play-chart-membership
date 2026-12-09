"""Adopt the current collector, then supervise a bounded parallel category queue."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import ctypes
from ctypes import wintypes
import os
from pathlib import Path

import batch
from batch import ROOT, now, paths, read_if_present, save_json
from shared_pacing import SharedPacer


class AttachedProcess:
    """Wait on an existing Windows process without restarting its collection."""
    def __init__(self, pid):
        self.pid, self.returncode = pid, None
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self.kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self.kernel.OpenProcess.restype = wintypes.HANDLE
        self.kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        self.kernel.WaitForSingleObject.restype = wintypes.DWORD
        self.kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.handle = self.kernel.OpenProcess(0x100000 | 0x1000, False, pid)
        if not self.handle:
            error = ctypes.get_last_error()
            if error != 87:  # ERROR_INVALID_PARAMETER: the process has exited.
                raise ctypes.WinError(error)
            self.returncode = -1

    def poll(self):
        if not self.handle:
            return self.returncode
        wait = self.kernel.WaitForSingleObject(self.handle, 0)
        if wait == 258:  # WAIT_TIMEOUT: still running.
            return None
        if wait != 0:
            raise ctypes.WinError(ctypes.get_last_error())
        code = wintypes.DWORD()
        if not self.kernel.GetExitCodeProcess(self.handle, ctypes.byref(code)):
            raise ctypes.WinError(ctypes.get_last_error())
        self.returncode = code.value
        self.close()
        return self.returncode

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None


def stop_queue(directory, state, reason):
    (directory / 'STOP').touch(exist_ok=True)
    with batch.OUTPUT_LOCK:
        state.update(state='stopping', message=reason)
        for item in state['categories']:
            if item['state'] == 'running':
                raw, _, _ = paths(item['run_name'])
                raw.mkdir(parents=True, exist_ok=True)
                (raw / 'STOP').touch(exist_ok=True)
        batch.record_event(directory, 'queue_stop_requested', reason=reason)
        batch.publish(directory, state)


def adopt_current(item, pid, state, directory):
    _, _, output = paths(item['run_name'])
    saved = read_if_present(output / 'process.json')
    if saved.get('pid') != pid:
        raise ValueError('Adopted PID differs from the recorded collector; refusing to start duplicates.')
    process = AttachedProcess(pid)
    item['state'] = 'running'
    state.update(state='waiting_for_current_category',
                 message='The existing collector is finishing first. Parallel collection starts after it finishes and validates.')
    batch.record_event(directory, 'adopting_collector', category=item['category'], pid=pid)
    try:
        code, reason = batch.monitor(process, item, state, directory)
    finally:
        process.close()
    item['exit_code'] = code
    if reason:
        item['state'] = 'stopped'
        return reason
    validation = read_if_present(output / 'validation.json')
    critical = batch.critical_failures(validation)
    if critical:
        item['state'] = 'failed'
        return 'Data integrity check failed for current category: ' + ', '.join(critical)
    item['state'] = batch.outcome(item['progress'], validation)
    item['validation_flags'] = [key for key, passed in validation.get('checks', {}).items() if not passed]
    if not item['state'].startswith('complete'):
        # Keep the completion barrier through normal checkpoint recovery.
        reason = batch.run_category(item, state, directory)
        if reason or not item['state'].startswith('complete'):
            return reason or 'Current category remains incomplete; parallel launch withheld.'
    batch.record_event(directory, 'adopted_category_finished', category=item['category'],
                       outcome=item['state'], flags=item.get('validation_flags', []))
    return None


def category_worker(item, state, directory):
    try:
        reason = batch.run_category(item, state, directory)
        if reason:
            stop_queue(directory, state, reason)
        batch.publish(directory, state)
        return reason
    except BaseException as error:
        stop_queue(directory, state, f'{item["category"]}: {error}')
        raise


def run_parallel(state, directory, concurrency):
    pending = [item for item in state['categories'] if item['state'] not in batch.TERMINAL]
    state.update(state='running', message=f'Up to {concurrency} concurrent categories share one request schedule and cooldown.')
    batch.publish(directory, state)
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [pool.submit(category_worker, item, state, directory) for item in pending]
        for future in as_completed(futures):
            future.result()
    if (directory / 'STOP').exists():
        state['state'] = 'stopped'
    else:
        state.update(state='queue_finished', message='All queued categories have been attempted. Review category status and validation flags.')
    batch.publish(directory, state)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--queue-name', required=True)
    parser.add_argument('--concurrency', type=int, default=3, choices=range(1, 7))
    parser.add_argument('--adopt-category')
    parser.add_argument('--adopt-pid', type=int)
    args = parser.parse_args()
    if Path(args.queue_name).name != args.queue_name or args.queue_name in ('', '.', '..'):
        parser.error('--queue-name must be a single directory name')
    if bool(args.adopt_category) != bool(args.adopt_pid):
        parser.error('--adopt-category and --adopt-pid must be supplied together')
    directory = ROOT / 'scratch/outputs/play_store' / args.queue_name
    import msvcrt
    with (directory / 'supervisor.lock').open('a+b') as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        state = read_if_present(directory / 'status.json')
        if not state:
            raise ValueError('Existing queue state is required.')
        state.update(supervisor_pid=os.getpid())
        state['settings'].update(read_if_present(directory / 'collection_policy.json'))
        state['settings'].update(concurrent_categories=args.concurrency,
                                 shared_request_interval_seconds=0.5, shared_search_interval_seconds=1.5)
        pacing_path = ROOT / 'data/interim/play_store' / args.queue_name / 'shared_pacing.sqlite'
        SharedPacer(pacing_path)
        os.environ['PLAY_STORE_RATE_DB'] = str(pacing_path)
        save_json(directory / 'parallel_configuration.json', {
            'configured_at': now(), 'concurrency': args.concurrency,
            'adopt_category': args.adopt_category, 'adopt_pid': args.adopt_pid,
            'shared_pacing_database': str(pacing_path.relative_to(ROOT)),
            'settings': state['settings']})
        try:
            if (directory / 'STOP').exists():
                state.update(state='stopped', message='Queue STOP exists; no work started.')
                batch.publish(directory, state)
                return
            active = [item for item in state['categories'] if item['state'] == 'running']
            if active and (len(active) != 1 or active[0]['category'] != args.adopt_category):
                raise ValueError('Unadopted active collectors exist; refusing to start duplicates.')
            if args.adopt_category:
                item = next(item for item in state['categories'] if item['category'] == args.adopt_category)
                reason = adopt_current(item, args.adopt_pid, state, directory)
                if reason:
                    stop_queue(directory, state, reason)
                    state['state'] = 'stopped'
                    batch.publish(directory, state)
                    return
            run_parallel(state, directory, args.concurrency)
        except BaseException as error:
            stop_queue(directory, state, str(error))
            state['state'] = 'supervisor_error'
            batch.publish(directory, state)
            raise


if __name__ == '__main__':
    main()
