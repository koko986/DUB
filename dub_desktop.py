"""Dub's native Windows application."""
if __name__ == '__main__':
    try:
        from burmese_dub.desktop.app import main
        main()
    except Exception:
        import ctypes
        import traceback
        from pathlib import Path
        log = Path(__file__).resolve().parent / '.cache' / 'desktop-crash.log'
        log.parent.mkdir(exist_ok=True)
        log.write_text(traceback.format_exc(), encoding='utf-8')
        ctypes.windll.user32.MessageBoxW(None, f'Dub could not start.\n\nDetails: {log}\n\nRun setup.ps1 -Desktop to install the interface.', 'Dub', 16)
        raise
