import json
import os
from pathlib import Path
import stat
import tempfile


class TokenCache:
    @classmethod
    def read(cls):
        if not cls.SKETCHFAB_CACHE_FILE:
            return {}
        no_follow = getattr(os, 'O_NOFOLLOW', 0)
        if not no_follow and Path(cls.SKETCHFAB_CACHE_FILE).is_symlink():
            raise OSError('Sketchfab cache is a symbolic link')
        try:
            descriptor = os.open(cls.SKETCHFAB_CACHE_FILE, os.O_RDONLY | no_follow)
        except FileNotFoundError:
            return {}

        with os.fdopen(descriptor, encoding='utf-8') as cache:
            if hasattr(os, 'fchmod') and stat.S_IMODE(os.fstat(descriptor).st_mode) & 0o077:
                os.fchmod(descriptor, 0o600)
            data = json.load(cache)
        if not isinstance(data, dict):
            raise ValueError('Invalid Sketchfab cache')
        return data

    @classmethod
    def get_key(cls, key):
        return cls.read().get(key)

    @classmethod
    def write(cls, data):
        if not cls.SKETCHFAB_CACHE_FILE:
            raise OSError('Sketchfab cache directory is unavailable')
        destination = Path(cls.SKETCHFAB_CACHE_FILE)
        destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(prefix='.cache-', dir=destination.parent)
        try:
            with os.fdopen(descriptor, 'w', encoding='utf-8') as cache:
                json.dump(data, cache)
            os.replace(temporary, destination)
        finally:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass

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
