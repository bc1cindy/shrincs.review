#!/usr/bin/env python3
import os
import pathlib
import tempfile

KEY = "00" * 48


def encode(next_value):
    return f"shrincs-counter-v1\n{KEY}\n{next_value}\n"


def file_id(st):
    return (st.st_dev, st.st_ino)


def check_store_file(path, expected):
    st = os.lstat(path)
    import stat as statmod
    if statmod.S_ISLNK(st.st_mode):
        return "StoreSymlink"
    if not statmod.S_ISREG(st.st_mode) or file_id(st) != expected:
        return "StoreReplaced"
    if st.st_nlink != 1:
        return "StoreHardLinked"
    return None


def persist(path, expected_id, next_value, link_after_check=None):
    err = check_store_file(path, expected_id)
    if err:
        return err, None
    if link_after_check is not None:
        os.link(path, link_after_check)
    tmp = str(path) + ".tmp"
    with open(tmp, "w") as f:
        f.write(encode(next_value))
        f.flush()
        os.fsync(f.fileno())
    new_id = file_id(os.stat(tmp))
    os.rename(tmp, path)
    return None, new_id


def open_store(path):
    st = os.lstat(path)
    import stat as statmod
    if statmod.S_ISLNK(st.st_mode):
        return "StoreSymlink", None
    if not statmod.S_ISREG(st.st_mode):
        return "InvalidStorePath", None
    with open(path, "rb") as f:
        opened_id = file_id(os.fstat(f.fileno()))
    err = check_store_file(path, opened_id)
    if err:
        return err, None
    data = pathlib.Path(path).read_text()
    lines = data.splitlines()
    return None, {"key": lines[1], "next": int(lines[2]), "id": file_id(st)}


def read_next(path):
    return int(pathlib.Path(path).read_text().splitlines()[2])


with tempfile.TemporaryDirectory() as td:
    root = pathlib.Path(td)
    store = root / "key.counter"
    backup_dir = root / "backup"
    backup_dir.mkdir()
    backup = backup_dir / "key.counter"

    store.write_text(encode(0))
    store_id = file_id(os.stat(store))
    assert read_next(store) == 0

    err, new_id = persist(store, store_id, 1, link_after_check=backup)
    assert err is None
    assert read_next(store) == 1
    assert os.stat(store).st_nlink == 1
    assert read_next(backup) == 0
    assert os.stat(backup).st_nlink == 1
    assert file_id(os.stat(store)) == new_id
    assert file_id(os.stat(backup)) != new_id

    open_err, opened = open_store(backup)
    assert open_err is None
    assert opened["next"] == 0
    assert opened["key"] == KEY
    print("RACE: persist ok, path next=1 nlink=1, backup link next=0 nlink=1, open(backup) ok with next=0")

    store2 = root / "check.counter"
    backup2 = root / "check.link"
    store2.write_text(encode(0))
    id2 = file_id(os.stat(store2))
    os.link(store2, backup2)
    err2, _ = persist(store2, id2, 1)
    assert err2 == "StoreHardLinked"
    print("CONTROL link before check: StoreHardLinked (refused)")

    store3 = root / "after.counter"
    backup3 = root / "after.link"
    store3.write_text(encode(0))
    id3 = file_id(os.stat(store3))
    err3, new_id3 = persist(store3, id3, 1)
    assert err3 is None
    os.link(store3, backup3)
    err4, _ = persist(store3, new_id3, 2)
    assert err4 == "StoreHardLinked"
    print("CONTROL link after rename: next persist refuses StoreHardLinked")

    print("OLD/NEW INODES DISTINCT:", file_id(os.stat(backup)) != file_id(os.stat(store)))
