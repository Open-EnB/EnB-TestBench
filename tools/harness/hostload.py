"""The machine's load while clients run: memory and CPU headroom for parallel runs (detrun.py --parallel).

    python tools/harness/hostload.py [--seconds N] [--every S] [--out FILE.csv]

Sample(every=2).start() samples in a thread until stop(): the machine's available memory and CPU (all cores, as
a percentage of the whole machine), and the game clients (client.exe) and test servers (testserver.exe) running:
how many, their working sets together, their CPU together. stop() returns a summary dict and summary_line() one
line ('host: ...'). Needs psutil; without it the sampler says so and records nothing.
"""
import argparse
import threading
import time

NAMES = ('client.exe', 'testserver.exe')


def _psutil():
    try:
        import psutil
        return psutil
    except ImportError:
        return None


class Sample:
    def __init__(self, every=2.0, csv=None):
        self.every = every
        self.csv = csv
        self.rows = []      # (t, avail_gb, cpu_pct, clients, client_gb, client_cpu_pct, servers)
        self._stop = threading.Event()
        self._thread = None
        self.error = None
        self.ps = _psutil()

    def _procs(self):
        out = []
        for p in self.ps.process_iter(['name']):
            n = (p.info.get('name') or '').lower()
            if n in NAMES:
                out.append(p)
        return out

    def _run(self):
        ps = self.ps
        ncpu = ps.cpu_count() or 1
        known = {}
        ps.cpu_percent(None)
        f = open(self.csv, 'w', encoding='utf-8', newline='\n') if self.csv else None
        if f:
            f.write('t,avail_gb,cpu_pct,clients,client_gb,client_cpu_pct,servers\n')
        t0 = time.time()
        try:
            while not self._stop.wait(self.every):
                vm = ps.virtual_memory()
                cpu = ps.cpu_percent(None)
                clients = servers = 0
                rss = ccpu = 0.0
                seen = set()
                for p in self._procs():
                    try:
                        key = (p.pid, p.create_time())
                        seen.add(key)
                        if key not in known:
                            known[key] = p
                            p.cpu_percent(None)         # the first call only starts the count
                            c = 0.0
                        else:
                            c = known[key].cpu_percent(None) / ncpu
                        if p.info['name'].lower() == 'client.exe':
                            clients += 1
                            rss += p.memory_info().rss
                            ccpu += c
                        else:
                            servers += 1
                    except (ps.NoSuchProcess, ps.AccessDenied):
                        continue
                for k in list(known):
                    if k not in seen:
                        del known[k]
                row = (round(time.time() - t0, 1), round(vm.available / 2**30, 2), round(cpu, 1), clients,
                       round(rss / 2**30, 2), round(ccpu, 1), servers)
                self.rows.append(row)
                if f:
                    f.write(','.join(str(x) for x in row) + '\n')
                    f.flush()
        except Exception as e:      # noqa: BLE001 - the sampler never fails a run
            self.error = repr(e)
        finally:
            if f:
                f.close()

    def start(self):
        if not self.ps:
            self.error = 'psutil missing'
            return self
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(self.every + 5)
        return self.summary()

    def summary(self):
        rows = self.rows
        if not rows:
            return {'samples': 0, 'error': self.error}
        busy = [r for r in rows if r[3]] or rows
        return {
            'samples': len(rows),
            'max_clients': max(r[3] for r in rows),
            'min_avail_gb': min(r[1] for r in rows),
            'max_client_gb': max(r[4] for r in rows),
            'cpu_avg': round(sum(r[2] for r in busy) / len(busy), 1),
            'cpu_max': max(r[2] for r in rows),
            'client_cpu_avg': round(sum(r[5] for r in busy) / len(busy), 1),
            'client_cpu_max': max(r[5] for r in rows),
            'error': self.error,
        }

    def summary_line(self):
        s = self.summary()
        if not s.get('samples'):
            return f'host: no samples ({s.get("error") or "too short"})'
        return (f'host: up to {s["max_clients"]} clients, their working sets up to {s["max_client_gb"]} GB, '
                f'available memory down to {s["min_avail_gb"]} GB; machine CPU {s["cpu_avg"]}% on average while '
                f'clients ran (peak {s["cpu_max"]}%), the clients\' share {s["client_cpu_avg"]}% '
                f'(peak {s["client_cpu_max"]}%) of {s["samples"]} samples')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--seconds', type=float, default=60)
    ap.add_argument('--every', type=float, default=2.0)
    ap.add_argument('--out')
    a = ap.parse_args(argv)
    s = Sample(a.every, a.out).start()
    time.sleep(a.seconds)
    s.stop()
    print(s.summary_line())
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
