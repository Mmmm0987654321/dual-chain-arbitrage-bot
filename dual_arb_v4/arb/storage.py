import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from .models import Token, WIF


def now(): return datetime.now(timezone.utc).isoformat()


class Storage:
    def __init__(self, path: str, start_balance: float):
        pathobj = Path(path)
        pathobj.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(pathobj), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        self.start_balance = start_balance
        with self.lock:
            self.conn.executescript('''
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS tokens(
                    mint TEXT PRIMARY KEY, symbol TEXT NOT NULL,
                    decimals INTEGER NOT NULL, enabled INTEGER NOT NULL DEFAULT 1);
                CREATE TABLE IF NOT EXISTS observations(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL,
                    symbol TEXT NOT NULL, buy_pool TEXT NOT NULL,
                    sell_pool TEXT NOT NULL, spread_pct REAL NOT NULL,
                    status TEXT NOT NULL, info TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS paper_fills(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL,
                    candidate_key TEXT NOT NULL, symbol TEXT NOT NULL,
                    size_usd REAL NOT NULL, simulated_net_usd REAL NOT NULL,
                    buy_pool TEXT NOT NULL, sell_pool TEXT NOT NULL,
                    details TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS filter_config(
                    name TEXT PRIMARY KEY, value_json TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS alerts(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL,
                    level TEXT NOT NULL, message TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS idx_obs_ts ON observations(ts);
                CREATE INDEX IF NOT EXISTS idx_fill_ts ON paper_fills(ts);
            ''')
            self.conn.execute('INSERT OR IGNORE INTO tokens(mint,symbol,decimals) VALUES(?,?,?)',
                              (WIF, 'WIF', 6))
            self.conn.commit()

    def load_filter_config(self) -> dict:
        with self.lock:
            rows=self.conn.execute('SELECT name,value_json FROM filter_config').fetchall()
        return {row['name']:json.loads(row['value_json']) for row in rows}

    def save_filter_config(self, changes: dict):
        with self.lock:
            for key,value in changes.items():
                self.conn.execute('INSERT INTO filter_config(name,value_json) VALUES(?,?) '
                                  'ON CONFLICT(name) DO UPDATE SET value_json=excluded.value_json',
                                  (key,json.dumps(value)))
            self.conn.commit()

    def tokens(self) -> list[Token]:
        with self.lock:
            rows = self.conn.execute('SELECT * FROM tokens ORDER BY symbol').fetchall()
        return [Token(r['symbol'], r['mint'], r['decimals'], bool(r['enabled'])) for r in rows]

    def add_token(self, token: Token):
        with self.lock:
            self.conn.execute('INSERT INTO tokens(mint,symbol,decimals,enabled) VALUES(?,?,?,?) '
                              'ON CONFLICT(mint) DO UPDATE SET symbol=excluded.symbol, '
                              'decimals=excluded.decimals, enabled=excluded.enabled',
                              (token.mint, token.symbol, token.decimals, int(token.enabled)))
            self.conn.commit()

    def remove_token(self, mint: str):
        with self.lock:
            self.conn.execute('DELETE FROM tokens WHERE mint = ?', (mint,))
            self.conn.commit()

    def record_observation(self, data: dict):
        with self.lock:
            self.conn.execute('INSERT INTO observations(ts,symbol,buy_pool,sell_pool,spread_pct,status,info) VALUES(?,?,?,?,?,?,?)',
                              (now(), data['token_symbol'], data['buy']['address'],
                               data['sell']['address'], data['spread_pct'], data['status'],
                               json.dumps(data)))
            # Guard database growth for unattended free servers
            self.conn.execute('DELETE FROM observations WHERE id NOT IN '
                              '(SELECT id FROM observations ORDER BY id DESC LIMIT 2000)')
            self.conn.commit()

    def recent_observations(self, limit=50):
        with self.lock:
            rows = self.conn.execute('SELECT ts,info FROM observations ORDER BY id DESC LIMIT ?', (limit,)).fetchall()
        return [dict(json.loads(r['info']), observed_at=r['ts']) for r in rows]

    def paper_fills(self, limit=100):
        with self.lock:
            rows = self.conn.execute('SELECT * FROM paper_fills ORDER BY id DESC LIMIT ?', (limit,)).fetchall()
        return [dict(r, details=json.loads(r['details'])) for r in rows]

    def balance(self):
        with self.lock:
            row = self.conn.execute('SELECT COALESCE(SUM(simulated_net_usd),0) as pnl, COUNT(*) AS n '
                                    'FROM paper_fills').fetchone()
        return {'starting_usd': self.start_balance,
                'simulated_pnl_usd': round(row['pnl'], 5),
                'simulated_balance_usd': round(self.start_balance + row['pnl'], 5),
                'simulated_fills': row['n']}

    def record_fill(self, candidate_key: str, symbol: str, size: float, net: float,
                    buy_pool: str, sell_pool: str, details: dict):
        if not (size > 0 and net == net): return False
        with self.lock:
            bal = self.conn.execute('SELECT COALESCE(SUM(simulated_net_usd),0) as pnl FROM paper_fills').fetchone()['pnl']
            if self.start_balance + bal < size: return False
            self.conn.execute('INSERT INTO paper_fills(ts,candidate_key,symbol,size_usd,simulated_net_usd,buy_pool,sell_pool,details) '
                              'VALUES(?,?,?,?,?,?,?,?)',
                              (now(), candidate_key, symbol, size, net, buy_pool, sell_pool, json.dumps(details)))
            self.conn.commit()
            return True

    def alert(self, level: str, message: str):
        with self.lock:
            self.conn.execute('INSERT INTO alerts(ts,level,message) VALUES(?,?,?)', (now(), level, message[:1000]))
            self.conn.execute('DELETE FROM alerts WHERE id NOT IN '
                              '(SELECT id FROM alerts ORDER BY id DESC LIMIT 250)')
            self.conn.commit()

    def alerts(self, limit=25):
        with self.lock:
            rows = self.conn.execute('SELECT * FROM alerts ORDER BY id DESC LIMIT ?', (limit,)).fetchall()
        return [dict(r) for r in rows]

    def close(self):
        with self.lock: self.conn.close()
