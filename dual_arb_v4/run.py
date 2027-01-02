import uvicorn
from arb.config import Settings

if __name__ == '__main__':
    cfg = Settings()
    if cfg.host not in ('127.0.0.1', 'localhost', '::1') and not cfg.dashboard_token:
        raise SystemExit('Refusing to bind publicly without DASHBOARD_TOKEN. Set a long secret in .env.')
    uvicorn.run('arb.app:app', host=cfg.host, port=cfg.port, reload=False, log_level='info')
