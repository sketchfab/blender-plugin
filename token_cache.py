import json
import os
from pathlib import Path
import stat
import tempfile


def _log_cache_failure(operation, error):
    details = [type(error).__name__]
    for field in ('errno', 'winerror'):
        value = getattr(error, field, None)
        if type(value) is int:
            details.append(f'{field}={value}')
    print(f'[Sketchfab] {operation} failed:', *details, flush=True)


class TokenCache:
    @classmethod
    def read(cls):
        if not cls.SKETCHFAB_CACHE_FILE:
            return {}
        no_follow = getattr(os, 'O_NOFOLLOW', 0)
        operation = 'Open token cache'
        try:
            if not no_follow and Path(cls.SKETCHFAB_CACHE_FILE).is_symlink():
                raise OSError('Sketchfab cache is a symbolic link')
            try:
                descriptor = os.open(cls.SKETCHFAB_CACHE_FILE, os.O_RDONLY | no_follow)
            except FileNotFoundError:
                return {}

            with os.fdopen(descriptor, encoding='utf-8') as cache:
                operation = 'Restrict token cache permissions'
                if (os.name == 'posix' and hasattr(os, 'fchmod')
                        and stat.S_IMODE(os.fstat(descriptor).st_mode) & 0o077):
                    os.fchmod(descriptor, 0o600)
                operation = 'Read token cache'
                data = json.load(cache)
            if not isinstance(data, dict):
                raise ValueError('Invalid Sketchfab cache')
        except (OSError, ValueError) as error:
            _log_cache_failure(operation, error)
            raise
        return data

    @classmethod
    def get_key(cls, key):
        return cls.read().get(key)

    @classmethod
    def write(cls, data):
        operation = 'Prepare token cache directory'
        temporary = None
        try:
            if not cls.SKETCHFAB_CACHE_FILE:
                raise OSError('Sketchfab cache directory is unavailable')
            destination = Path(cls.SKETCHFAB_CACHE_FILE)
            destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            operation = 'Create temporary token cache'
            descriptor, temporary = tempfile.mkstemp(prefix='.cache-', dir=destination.parent)
            operation = 'Write temporary token cache'
            with os.fdopen(descriptor, 'w', encoding='utf-8') as cache:
                json.dump(data, cache)
            operation = 'Replace token cache'
            os.replace(temporary, destination)
            temporary = None
        except (OSError, TypeError, ValueError) as error:
            _log_cache_failure(operation, error)
            raise
        finally:
            if temporary is not None:
                try:
                    os.unlink(temporary)
                except FileNotFoundError:
                    pass
                except OSError as error:
                    _log_cache_failure('Remove temporary token cache', error)

    @classmethod
    def save_key(cls, key, value):
        try:
            data = cls.read()
        except ValueError:
            data = {}
        except OSError:
            if not Path(cls.SKETCHFAB_CACHE_FILE).is_symlink():
                raise
            data = {}
        data[key] = value
        cls.write(data)

    @classmethod
    def delete_keys(cls, *keys):
        try:
            data = cls.read()
        except ValueError:
            cls.write({})
            return
        if any(key in data for key in keys):
            for key in keys:
                data.pop(key, None)
            cls.write(data)
