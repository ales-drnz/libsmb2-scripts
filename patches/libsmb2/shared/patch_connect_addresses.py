# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Finish a connect to a server with several addresses properly.

A connect that fails left its sockets, and their count, in the context.
The next connect on it allocates a new array, but stored its socket at the
old index, past the end: a heap overflow after a server that refused the
connection or did not answer.

It also stopped short of what it promises. The sync calls polled only the
first address, so one that does not answer hid a second one that does. An
address that failed ended the connect while another was still connecting.
When the next address failed at once the error came back positive, which
looks like success. With no timeout set a sync connect gave up after a
second. The event callbacks were not told of a socket that was closed, nor
which events the second one waits for.

Every connect now ends in smb2_connect_done(), which closes the sockets
that are left before it calls the callback, and fails only once no address
is left. The sync calls poll up to eight addresses at a time. A second connect while one is
pending is refused.

One address that answers connects as before. With no timeout, a host that
does not answer is waited for as long as the system does.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/socket.c", "smb2_connecting_fd_failed("))

p.replace(
    "include/libsmb2-private.h",
    "void smb2_close_connecting_fds(struct smb2_context *smb2);\n",
    "void smb2_close_connecting_fds(struct smb2_context *smb2);\n"
    "void smb2_connect_done(struct smb2_context *smb2, int status);\n",
)
p.replace(
    "lib/init.c",
    "           smb2->connect_cb(smb2, SMB2_STATUS_CANCELLED,\n"
    "                         NULL, smb2->connect_data);\n"
    "           smb2->connect_cb = NULL;\n",
    "           smb2_connect_done(smb2, ECANCELED);\n",
)
p.replace(
    "lib/socket.c",
    "\n"
    "        close(fd);\n",
    "\n"
    "        if (smb2->change_fd) {\n"
    "                smb2->change_fd(smb2, fd, SMB2_DEL_FD);\n"
    "        }\n"
    "        close(fd);\n",
)
p.replace(
    "lib/socket.c",
    "int\n"
    "smb2_service_fd(struct smb2_context *smb2, t_socket fd, int revents)\n",
    "/*\n"
    " * Connecting to one of the addresses failed. Returns 0 if we are still\n"
    " * connecting to another one, or -1 if this was the last.\n"
    " */\n"
    "static int\n"
    "smb2_connecting_fd_failed(struct smb2_context *smb2, t_socket fd)\n"
    "{\n"
    "        smb2_close_connecting_fd(smb2, fd);\n"
    "        if (smb2->next_addrinfo != NULL &&\n"
    "            smb2_connect_async_next_addr(smb2, smb2->next_addrinfo) == 0) {\n"
    "                return 0;\n"
    "        }\n"
    "        return smb2->connecting_fds_count > 0 ? 0 : -1;\n"
    "}\n"
    "\n"
    "/* Report the result of smb2_connect_async(). The callback may connect\n"
    " * again, so nothing of this connect can be left when it runs. */\n"
    "void\n"
    "smb2_connect_done(struct smb2_context *smb2, int status)\n"
    "{\n"
    "        smb2_command_cb cb = smb2->connect_cb;\n"
    "        void *cb_data = smb2->connect_data;\n"
    "\n"
    "        smb2_close_connecting_fds(smb2);\n"
    "        smb2->connect_cb = NULL;\n"
    "        smb2->connect_data = NULL;\n"
    "        if (cb) {\n"
    "                cb(smb2, status, NULL, cb_data);\n"
    "        }\n"
    "}\n"
    "\n"
    "int\n"
    "smb2_service_fd(struct smb2_context *smb2, t_socket fd, int revents)\n",
)
p.replace(
    "lib/socket.c",
    "                if (smb2->next_addrinfo != NULL) {\n"
    "                    int err = smb2_connect_async_next_addr(smb2,\n"
    "                                                           smb2->next_addrinfo);\n"
    "                    return err == 0 ? 0 : -1;\n",
    "                if (smb2->next_addrinfo != NULL &&\n"
    "                    smb2_connect_async_next_addr(smb2,\n"
    "                                                 smb2->next_addrinfo) != 0 &&\n"
    "                    smb2->connecting_fds_count == 0) {\n"
    "                        return -1;\n",
)
p.replace(
    "lib/socket.c",
    "                }\n"
    "                if (ret < 0) {\n"
    "                        if (smb2->connect_cb) {\n"
    "                                smb2->connect_cb(smb2, EIO, NULL,\n"
    "                                                 smb2->connect_data);\n"
    "                                smb2->connect_cb = NULL;\n"
    "                        }\n",
    "                }\n"
    "                if (ret < 0) {\n"
    "                        smb2_connect_done(smb2, EIO);\n",
)
p.replace(
    "lib/socket.c",
    "                        if (smb2->connect_cb) {\n"
    "                                smb2->connect_cb(smb2, 0, NULL,\n"
    "                                                 smb2->connect_data);\n"
    "                                smb2->connect_cb = NULL;\n"
    "                        }\n"
    "                }\n"
    "                goto out;\n",
    "                        smb2_connect_done(smb2, 0);\n"
    "                }\n"
    "                goto out;\n",
)
p.replace(
    "lib/socket.c",
    "                ret = smb2_rdma_service(smb2);\n"
    "                if (ret < 0) {\n"
    "                        if (smb2->connect_cb) {\n"
    "                                smb2->connect_cb(smb2, EIO, NULL,\n"
    "                                                 smb2->connect_data);\n"
    "                                smb2->connect_cb = NULL;\n"
    "                        }\n",
    "                ret = smb2_rdma_service(smb2);\n"
    "                if (ret < 0) {\n"
    "                        smb2_connect_done(smb2, EIO);\n",
)
p.replace(
    "lib/socket.c",
    "                        if (smb2->connect_cb) {\n"
    "                                smb2->connect_cb(smb2, 0, NULL,\n"
    "                                                 smb2->connect_data);\n"
    "                                smb2->connect_cb = NULL;\n"
    "                        }\n"
    "                }\n"
    "                if (!was_connected || !smb2_rdma_connected(smb2)) {\n",
    "                        smb2_connect_done(smb2, 0);\n"
    "                }\n"
    "                if (!was_connected || !smb2_rdma_connected(smb2)) {\n",
)
p.replace(
    "lib/socket.c",
    "                if (!SMB2_VALID_SOCKET(smb2->fd) && smb2->next_addrinfo != NULL) {\n"
    "                        /* Connecting fd failed, try to connect to the next addr */\n"
    "                        smb2_close_connecting_fd(smb2, fd);\n"
    "\n"
    "                        err = smb2_connect_async_next_addr(smb2, smb2->next_addrinfo);\n"
    "                        /* error already set by connect_async_ai() */\n"
    "                        if (err == 0) {\n"
    "                                return 0;\n"
    "                        }\n"
    "                } else if (getsockopt(fd, SOL_SOCKET, SO_ERROR, (char *)&err, &err_size) != 0 || err != 0) {\n",
    "                if (getsockopt(fd, SOL_SOCKET, SO_ERROR, (char *)&err, &err_size) != 0 || err != 0) {\n",
)
p.replace(
    "lib/socket.c",
    "                if (smb2->connect_cb) {\n"
    "                        smb2->connect_cb(smb2, err, NULL, smb2->connect_data);\n"
    "                        smb2->connect_cb = NULL;\n",
    "                if (!SMB2_VALID_SOCKET(smb2->fd)) {\n"
    "                        if (smb2_connecting_fd_failed(smb2, fd) == 0) {\n"
    "                                goto out;\n"
    "                        }\n"
    "                        smb2_connect_done(smb2, err ? err : EIO);\n",
)
p.replace(
    "lib/socket.c",
    "                                if (!SMB2_VALID_SOCKET(smb2->fd) &&\n"
    "                                    smb2->next_addrinfo != NULL) {\n"
    "                                        smb2_close_connecting_fd(smb2, fd);\n"
    "                                        err = smb2_connect_async_next_addr(\n"
    "                                                smb2, smb2->next_addrinfo);\n"
    "                                        if (err == 0) {\n"
    "                                                return 0;\n"
    "                                        }\n"
    "                                }\n",
    "",
)
p.replace(
    "lib/socket.c",
    "                                smb2->connect_cb(smb2, err, NULL,\n"
    "                                                 smb2->connect_data);\n"
    "                                smb2->connect_cb = NULL;\n",
    "                                if (smb2_connecting_fd_failed(smb2, fd) == 0) {\n"
    "                                        goto out;\n"
    "                                }\n"
    "                                smb2_connect_done(smb2, err);\n",
)
p.replace(
    "lib/socket.c",
    "                        if (smb2->next_addrinfo != NULL) {\n"
    "                                /* Connecting fd failed, try to connect to the next addr */\n"
    "                                smb2_close_connecting_fd(smb2, fd);\n"
    "\n"
    "                                err = smb2_connect_async_next_addr(smb2, smb2->next_addrinfo);\n"
    "                                /* error already set by connect_async_ai() */\n"
    "                                if (err == 0) {\n"
    "                                        return 0;\n"
    "                                }\n"
    "                        } else {\n"
    "                                smb2_set_error(smb2, \"smb2_service: socket error \"\n"
    "                                                \"%s(%d) while connecting.\",\n"
    "                                                strerror(err), err);\n",
    "                        smb2_set_error(smb2, \"smb2_service: socket error \"\n"
    "                                        \"%s(%d) while connecting.\",\n"
    "                                        strerror(err), err);\n"
    "                        if (smb2_connecting_fd_failed(smb2, fd) == 0) {\n"
    "                                goto out;\n",
)
p.replace(
    "lib/socket.c",
    "\n"
    "                        if (smb2->connect_cb) {\n"
    "                                smb2->connect_cb(smb2, err,\n"
    "                                                 NULL, smb2->connect_data);\n"
    "                                smb2->connect_cb = NULL;\n"
    "                        }\n",
    "                        smb2_connect_done(smb2, err);\n",
)
p.replace(
    "lib/socket.c",
    "                smb2_close_connecting_fds(smb2);\n"
    "\n",
    "",
)
p.replace(
    "lib/socket.c",
    "                if (smb2->connect_cb) {\n"
    "                        smb2->connect_cb(smb2, 0, NULL,        smb2->connect_data);\n"
    "                        smb2->connect_cb = NULL;\n"
    "                }\n",
    "                smb2_connect_done(smb2, 0);\n",
)
p.replace(
    "lib/socket.c",
    "                                smb2_change_events(smb2, fd, POLLOUT);\n",
    "                                /* These are the events of another fd */\n"
    "                                smb2->events = 0;\n"
    "                                smb2_change_events(smb2, fd, POLLOUT);\n",
)
p.replace(
    "lib/socket.c",
    "                        break;\n"
    "                }\n",
    "                        return 0;\n"
    "                }\n",
)
p.replace(
    "lib/socket.c",
    "        return err;\n"
    "}\n"
    "\n"
    "/* Copied from FFmpeg: libavformat/network.c */\n",
    "        smb2->next_addrinfo = NULL;\n"
    "        return err;\n"
    "}\n"
    "\n"
    "/* Copied from FFmpeg: libavformat/network.c */\n",
)
p.replace(
    "lib/socket.c",
    "\n"
    "        addr = strdup(server);\n",
    "\n"
    "        if (smb2->connect_cb) {\n"
    "                smb2_set_error(smb2, \"Trying to connect but already \"\n"
    "                               \"connecting.\");\n"
    "                return -EINVAL;\n"
    "        }\n"
    "\n"
    "        addr = strdup(server);\n",
)
p.replace(
    "lib/sync.c",
    "#include \"libsmb2-private.h\"\n",
    "#include \"libsmb2-private.h\"\n"
    "\n"
    "/* How many addresses a sync connect tries at the same time */\n"
    "#define SYNC_CONNECT_FDS 8\n"
    "\n"
    "/*\n"
    " * Wait for a connection to one of the addresses of the server, trying the\n"
    " * next one when the timeout of smb2_get_fds() is reached.\n"
    " */\n"
    "static int service_connect(struct smb2_context *smb2)\n"
    "{\n"
    "        struct pollfd pfd[SYNC_CONNECT_FDS];\n"
    "        const t_socket *fds;\n"
    "        size_t i, count;\n"
    "        int timeout, ready;\n"
    "\n"
    "        fds = smb2_get_fds(smb2, &count, &timeout);\n"
    "        if (count >= SYNC_CONNECT_FDS) {\n"
    "                count = SYNC_CONNECT_FDS;\n"
    "                timeout = -1;\n"
    "        }\n"
    "        memset(pfd, 0, sizeof(pfd));\n"
    "        for (i = 0; i < count; i++) {\n"
    "                pfd[i].fd = fds[i];\n"
    "                pfd[i].events = POLLOUT;\n"
    "        }\n"
    "        ready = poll(pfd, count, timeout < 0 ? 1000 : timeout);\n"
    "        if (ready < 0) {\n"
    "                if (errno != EINTR) {\n"
    "                        smb2_set_error(smb2, \"Poll failed\");\n"
    "                        return -1;\n"
    "                }\n"
    "                return 0;\n"
    "        }\n"
    "        if (ready == 0 && timeout >= 0) {\n"
    "                return smb2_service_fd(smb2, -1, 0);\n"
    "        }\n"
    "        for (i = 0; i < count; i++) {\n"
    "                if (pfd[i].revents &&\n"
    "                    smb2_service_fd(smb2, pfd[i].fd, pfd[i].revents) < 0) {\n"
    "                        return -1;\n"
    "                }\n"
    "        }\n"
    "        return 0;\n"
    "}\n",
)
p.replace(
    "lib/sync.c",
    "                smb2_close_context(smb2);\n",
    "                smb2_close_context(smb2);\n"
    "        }\n"
    "        /* So is a connect that did not get that far. */\n"
    "        if (smb2->connect_cb) {\n"
    "                smb2_connect_done(smb2, ECANCELED);\n",
)
p.replace(
    "lib/sync.c",
    "        time_t t = time(NULL);\n",
    "        time_t t = time(NULL);\n"
    "\n"
    "        /* A connect, until one of the addresses answers */\n"
    "        while (!cb_data->is_finished && !SMB2_VALID_SOCKET(smb2->fd) &&\n"
    "               smb2->connecting_fds_count > 0) {\n"
    "                if (smb2->timeout && time(NULL) - t > smb2->timeout) {\n"
    "                        smb2_set_error(smb2, \"Timeout expired and no connection exists\\n\");\n"
    "                        return -1;\n"
    "                }\n"
    "                if (service_connect(smb2) < 0) {\n"
    "                        if (cb_data->is_finished) {\n"
    "                                return 1;\n"
    "                        }\n"
    "                        smb2_set_error(smb2, \"smb2_service failed with : %s\\n\",\n"
    "                                       smb2_get_error(smb2));\n"
    "                        return -1;\n"
    "                }\n"
    "        }\n",
)

p.done("Patched socket.c, sync.c, init.c: a connect tries every address and leaves nothing behind")
