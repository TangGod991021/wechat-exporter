# -*- coding: utf-8 -*-
"""群聊可见性回归测试（合成数据库，不读取真实微信数据）。

微信 4.x 的会话表只保留产生过会话的聊天；部分已加入的群只在
contact.db 里，且新建群的 remark/nick_name 可能为空。会话列表必须
补全这些群，并用成员昵称拼出可搜索的默认群名。
"""
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.core.export import ChatStore  # noqa: E402

sys.stdout.reconfigure(encoding='utf-8', errors='replace')


def _row(username, remark='', nick='', in_room=1, rowid=None):
    return (rowid, username, remark, nick, in_room)


def _init(root, with_room_tables=True):
    """contact 表按真实微信 4.x 结构建表（含 id / is_in_chat_room）。"""
    os.makedirs(os.path.join(root, 'session'))
    os.makedirs(os.path.join(root, 'contact'))
    c = sqlite3.connect(os.path.join(root, 'contact', 'contact.db'))
    c.execute('create table contact('
              'id integer primary key, username text, remark text, '
              'nick_name text, is_in_chat_room integer)')
    if with_room_tables:
        c.execute('create table chat_room(id integer primary key, username text)')
        c.execute('create table chatroom_member(room_id integer, member_id integer)')
    c.commit()
    c.close()
    c = sqlite3.connect(os.path.join(root, 'session', 'session.db'))
    c.execute('create table SessionTable(username text, last_timestamp int, summary text)')
    c.commit()
    c.close()


def _insert_contacts(root, rows):
    c = sqlite3.connect(os.path.join(root, 'contact', 'contact.db'))
    c.executemany('insert into contact values (?, ?, ?, ?, ?)', rows)
    c.commit()
    c.close()


def test_contact_only_group_is_listed():
    """会话表没有行、但联系人库仍在群里的群，也应出现在会话列表。"""
    with tempfile.TemporaryDirectory() as td:
        _init(td)
        _insert_contacts(td, [_row('123456@chatroom', '', '只有联系人的群', 1)])
        items = {s['username']: s for s in ChatStore(td).sessions()}
        assert '123456@chatroom' in items, list(items)
        assert items['123456@chatroom']['is_group'] is True
        assert items['123456@chatroom']['name'] == '只有联系人的群'
        assert items['123456@chatroom']['last_time'] == 0
    print('OK: 联系人库中有、会话表没有的群会被补全会话列表')


def test_unnamed_group_uses_member_names():
    """群备注/昵称为空时，用成员昵称拼出默认群名，保证可搜索。"""
    with tempfile.TemporaryDirectory() as td:
        _init(td)
        c = sqlite3.connect(os.path.join(td, 'session', 'session.db'))
        c.execute('insert into SessionTable values (?, ?, ?)',
                  ('900001@chatroom', 1760000000, '最后一条'))
        c.commit()
        c.close()
        _insert_contacts(td, [
            _row('900001@chatroom', '', '', 1, rowid=7),
            _row('wxid_a', '张三', '小张', 0, rowid=2),
            _row('wxid_b', '', '李四', 0, rowid=3),
        ])
        c = sqlite3.connect(os.path.join(td, 'contact', 'contact.db'))
        c.execute('insert into chat_room(id, username) values (7, ?)',
                  ('900001@chatroom',))
        c.executemany('insert into chatroom_member values (7, ?)', [(2,), (3,)])
        c.commit()
        c.close()
        items = {s['username']: s for s in ChatStore(td).sessions()}
        name = items['900001@chatroom']['name']
        assert name == '张三、李四', name
    print('OK: 无本地群名的群用成员昵称拼出默认群名')


def test_left_group_is_hidden():
    """已退出/被移出的群（is_in_chat_room=2）不应补回列表。"""
    with tempfile.TemporaryDirectory() as td:
        _init(td)
        _insert_contacts(td, [
            _row('111111@chatroom', '', '已退出的群', 2),
            _row('222222@chatroom', '', '仍在的群', 1),
        ])
        names = {s['username'] for s in ChatStore(td).sessions()}
        assert '111111@chatroom' not in names, names
        assert '222222@chatroom' in names, names
    print('OK: 已退出的群不会补全会话列表')


def test_legacy_schema_without_room_tables():
    """旧版本 contact.db 没有 is_in_chat_room / chat_room 表时不能报错。"""
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, 'session'))
        os.makedirs(os.path.join(td, 'contact'))
        c = sqlite3.connect(os.path.join(td, 'contact', 'contact.db'))
        c.execute('create table contact(username text, remark text, nick_name text)')
        c.execute('insert into contact values (?, ?, ?)',
                  ('333333@chatroom', '', '老版本群'))
        c.commit()
        c.close()
        c = sqlite3.connect(os.path.join(td, 'session', 'session.db'))
        c.execute('create table SessionTable(username text, last_timestamp int, summary text)')
        c.commit()
        c.close()
        items = {s['username']: s for s in ChatStore(td).sessions()}
        assert items['333333@chatroom']['name'] == '老版本群', items
    print('OK: 兼容缺少分组表的旧版 contact.db')


def main():
    test_contact_only_group_is_listed()
    test_unnamed_group_uses_member_names()
    test_left_group_is_hidden()
    test_legacy_schema_without_room_tables()
    print('群聊可见性测试全部通过')


if __name__ == '__main__':
    main()
