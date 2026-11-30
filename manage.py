#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""
import os
import sys
from pathlib import Path
import shutil


def _configure_default_db_path():
    """
    Em Windows, o SQLite dentro do MEGA/OneDrive pode dar lock/disk I/O error.
    Quando possível, usa por padrão um DB em %LOCALAPPDATA%\\seorganiza\\db.sqlite3,
    copiando o db.sqlite3 do projeto na primeira execução.

    Para forçar outro caminho, defina SEORGANIZA_DB_PATH.
    Para manter o DB do projeto, defina SEORGANIZA_USE_PROJECT_DB=1.
    """
    if os.getenv('SEORGANIZA_USE_PROJECT_DB') == '1':
        return

    # Se o usuário já definiu um caminho, tenta ao menos garantir que não ficou um DB vazio (0 bytes).
    explicit_path = os.getenv('SEORGANIZA_DB_PATH')
    project_db = Path(__file__).resolve().parent / 'db.sqlite3'
    if explicit_path:
        try:
            explicit_db = Path(explicit_path)
            explicit_db.parent.mkdir(parents=True, exist_ok=True)
            if project_db.exists() and (not explicit_db.exists() or explicit_db.stat().st_size == 0):
                shutil.copy2(project_db, explicit_db)
        except OSError:
            pass
        return

    # Usa TEMP por padrão (mais confiável para escrita do SQLite em alguns ambientes).
    base_dir = os.getenv('TEMP') or os.getenv('TMP') or os.getenv('LOCALAPPDATA')
    if not base_dir:
        return

    target_dir = Path(base_dir) / 'seorganiza'
    target_db = target_dir / 'db.sqlite3'
    project_db = Path(__file__).resolve().parent / 'db.sqlite3'

    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        if project_db.exists():
            # Se o DB ainda não existe (ou ficou zerado), tenta copiar do projeto para manter dados.
            if (not target_db.exists()) or target_db.stat().st_size == 0:
                try:
                    shutil.copy2(project_db, target_db)
                except OSError:
                    # Se falhar (lock/IO), segue com o DB do AppData mesmo assim (será migrado).
                    pass
        os.environ['SEORGANIZA_DB_PATH'] = str(target_db)
    except OSError:
        # Se não for possível usar AppData, mantém o padrão do settings (db.sqlite3 do projeto).
        return


def _auto_migrate_for_runserver(argv):
    if len(argv) < 2 or argv[1] != 'runserver':
        return

    try:
        db_path = os.getenv('SEORGANIZA_DB_PATH')
        if db_path:
            print(f'[seorganiza] Usando SQLite em: {db_path}', file=sys.stderr)
        import django
        from django.core.management import call_command

        django.setup()
        call_command('migrate', interactive=False)
    except Exception as exc:
        print(f'[seorganiza] Aviso: não foi possível aplicar migrations automaticamente: {exc}', file=sys.stderr)


def main():
    """Run administrative tasks."""
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'seorganiza.settings')
    _configure_default_db_path()
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    _auto_migrate_for_runserver(sys.argv)
    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    main()
