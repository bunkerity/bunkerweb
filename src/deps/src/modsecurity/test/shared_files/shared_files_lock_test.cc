/*
 * ModSecurity, http://www.modsecurity.org/
 * Copyright (c) 2026 OWASP (https://owasp.org)
 *
 * You may not use this file except in compliance with
 * the License.  You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * If any of the files related to licensing are missing or if you have any
 * other questions related to licensing please contact Trustwave Holdings, Inc.
 * directly using the email address security@modsecurity.org.
 *
 */

/*
 * Tests for the locking in utils::SharedFiles::write(), the function that
 * appends Serial audit log records, Concurrent audit log index lines and
 * debug log lines to a file shared by several processes and threads.
 *
 * - interrupted_wait: another process holds the lock on the file while a
 *   writer waits for it and receives signals from a handler installed
 *   without SA_RESTART. The record must not be written before the other
 *   process releases the lock.
 * - threads_of_one_process: two threads of one process write a long record
 *   each to the same FIFO, under two names (so they do not share a stdio
 *   stream lock). The reader drains the FIFO slowly, so the first writer is
 *   still inside the locked section when the second one arrives. Each
 *   record must come out in one piece. This checks that the locked section
 *   excludes the other threads of the process; it does not run a second
 *   process.
 *
 * The program prints ":test-result: PASS|FAIL <name>" lines for
 * test/custom-test-driver and exits with a non-zero status on a failure.
 */

#include <fcntl.h>
#include <signal.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <poll.h>
#include <unistd.h>

#include <cerrno>
#include <chrono>
#include <cstdlib>
#include <iostream>
#include <string>
#include <thread>
#include <vector>

#include "src/utils/shared_files.h"

using modsecurity::utils::SharedFiles;

namespace {

int g_notify_fd = -1;
volatile sig_atomic_t g_notified = 0;


void sleepMs(int ms) {
    std::this_thread::sleep_for(std::chrono::milliseconds(ms));
}


bool report(const std::string &name, bool ok, const std::string &why) {
    std::cout << ":test-result: " << (ok ? "PASS " : "FAIL ") << name;
    if (!ok) {
        std::cout << " (" << why << ")";
    }
    std::cout << std::endl;
    return ok;
}


void onAlarm(int) {
    if (!g_notified) {
        g_notified = 1;
        ssize_t r = ::write(g_notify_fd, "s", 1);
        (void) r;
    }
}


// Runs in a forked child: open the shared file, write one record, exit.
[[noreturn]] void writeRecordAndExit(const std::string &path,
    const std::string &record) {
    std::string error;
    SharedFiles &files = SharedFiles::getInstance();
    if (!files.open(path, &error)) {
        _exit(10);
    }
    bool ok = files.write(path, record, &error);
    files.close(path);
    _exit(ok ? 0 : 11);
}


bool waitChild(pid_t pid) {
    int status = 0;
    while (waitpid(pid, &status, 0) == -1) {
        if (errno != EINTR) {
            return false;
        }
    }
    return WIFEXITED(status) && WEXITSTATUS(status) == 0;
}


bool testInterruptedWait(const std::string &dir) {
    const std::string name = "interrupted_wait";
    const std::string path = dir + "/interrupted.log";
    const std::string record = "record written by the child\n";

    int fd = open(path.c_str(), O_WRONLY | O_CREAT | O_APPEND, 0600);
    if (fd == -1) {
        return report(name, false, "cannot create the test file");
    }
    struct flock lock {};
    lock.l_type = F_WRLCK;
    lock.l_whence = SEEK_SET;
    if (fcntl(fd, F_SETLK, &lock) == -1) {
        close(fd);
        return report(name, false, "cannot lock the test file");
    }

    int notify[2];
    if (pipe(notify) == -1) {
        close(fd);
        return report(name, false, "pipe() failed");
    }

    pid_t pid = fork();
    if (pid == -1) {
        close(fd);
        close(notify[0]);
        close(notify[1]);
        return report(name, false, "fork() failed");
    }
    if (pid == 0) {
        close(notify[0]);
        g_notify_fd = notify[1];
        struct sigaction sa {};
        sa.sa_handler = onAlarm;
        sigemptyset(&sa.sa_mask);
        sa.sa_flags = 0;  // no SA_RESTART: the wait returns EINTR
        sigaction(SIGALRM, &sa, nullptr);
        struct itimerval timer {};
        timer.it_value.tv_usec = 50000;
        timer.it_interval.tv_usec = 50000;
        setitimer(ITIMER_REAL, &timer, nullptr);
        writeRecordAndExit(path, record);
    }
    close(notify[1]);

    // Wait for the first signal in the child, then give it time to be
    // interrupted while it waits for the lock.
    struct pollfd pfd {};
    pfd.fd = notify[0];
    pfd.events = POLLIN;
    bool signalled = poll(&pfd, 1, 10000) == 1;
    sleepMs(500);

    struct stat st {};
    fstat(fd, &st);
    off_t sizeWhileLocked = st.st_size;

    lock.l_type = F_UNLCK;
    fcntl(fd, F_SETLK, &lock);
    bool childOk = waitChild(pid);
    fstat(fd, &st);
    off_t sizeAfter = st.st_size;
    close(fd);
    close(notify[0]);

    if (!signalled) {
        return report(name, false, "the child received no signal");
    }
    if (sizeWhileLocked != 0) {
        return report(name, false,
            "record written while another process held the lock");
    }
    if (!childOk) {
        return report(name, false, "write() failed in the child");
    }
    if (sizeAfter != static_cast<off_t>(record.size())) {
        return report(name, false, "record missing after the lock was "
            "released");
    }
    return report(name, true, "");
}


bool testThreadsOfOneProcess(const std::string &dir) {
    const std::string name = "threads_of_one_process";
    const std::string fifo = dir + "/threads.fifo";
    const std::string alias = dir + "/threads-alias.fifo";
    const size_t recordSize = 1024 * 1024;

    // The link target is relative to the link's own directory.
    if (mkfifo(fifo.c_str(), 0600) == -1
        || symlink("threads.fifo", alias.c_str()) == -1) {
        return report(name, false, "cannot create the FIFO");
    }
    int rfd = open(fifo.c_str(), O_RDONLY | O_NONBLOCK);
    if (rfd == -1) {
        return report(name, false, "cannot open the FIFO");
    }
    fcntl(rfd, F_SETFL, fcntl(rfd, F_GETFL) & ~O_NONBLOCK);

    int opened[2];
    if (pipe(opened) == -1) {
        close(rfd);
        return report(name, false, "pipe() failed");
    }

    pid_t pid = fork();
    if (pid == -1) {
        close(rfd);
        close(opened[0]);
        close(opened[1]);
        return report(name, false, "fork() failed");
    }
    if (pid == 0) {
        close(rfd);
        close(opened[0]);
        SharedFiles &files = SharedFiles::getInstance();
        std::string e1, e2;
        if (!files.open(fifo, &e1) || !files.open(alias, &e2)) {
            _exit(10);
        }
        // Both names are open: the parent may now treat EOF as the end.
        ssize_t r = ::write(opened[1], "o", 1);
        (void) r;
        close(opened[1]);
        bool ok1 = false, ok2 = false;
        std::thread first([&] {
            ok1 = files.write(fifo, std::string(recordSize, 'a') + "\n",
                &e1);
        });
        // The FIFO is full and nobody reads it yet: the first writer is
        // now blocked inside the locked section.
        sleepMs(300);
        std::thread second([&] {
            ok2 = files.write(alias, std::string(recordSize, 'b') + "\n",
                &e2);
        });
        first.join();
        second.join();
        files.close(fifo);
        files.close(alias);
        _exit(ok1 && ok2 ? 0 : 11);
    }

    close(opened[1]);
    char byte;
    bool childOpened = read(opened[0], &byte, 1) == 1;
    close(opened[0]);
    if (!childOpened) {
        close(rfd);
        waitChild(pid);
        return report(name, false, "the child could not open the FIFO");
    }
    sleepMs(600);

    // Drain slowly, so that both writers are blocked on the FIFO at the
    // same time unless the second one waits for the first.
    std::string out;
    std::vector<char> buf(4096);
    bool childDone = false, childOk = false;
    for (;;) {
        ssize_t n = read(rfd, buf.data(), buf.size());
        if (n > 0) {
            out.append(buf.data(), n);
            usleep(200);
            continue;
        }
        if (n == -1 && errno == EINTR) {
            continue;
        }
        if (n == -1) {
            break;
        }
        // EOF: every writer has closed the FIFO.
        if (!childDone) {
            childOk = waitChild(pid);
            childDone = true;
        }
        break;
    }
    if (!childDone) {
        kill(pid, SIGKILL);
        waitChild(pid);
    }
    close(rfd);

    if (!childOk) {
        return report(name, false, "write() failed in the child");
    }
    if (out.size() != 2 * (recordSize + 1)) {
        return report(name, false, "unexpected amount of data: "
            + std::to_string(out.size()));
    }
    size_t start = 0;
    char seen = 0;
    for (int i = 0; i < 2; i++) {
        size_t end = out.find('\n', start);
        if (end == std::string::npos || end - start != recordSize) {
            return report(name, false, "records are interleaved");
        }
        char c = out[start];
        if ((c != 'a' && c != 'b') || c == seen
            || out.find_first_not_of(c, start) != end) {
            return report(name, false, "records are interleaved");
        }
        seen = c;
        start = end + 1;
    }
    return report(name, true, "");
}

}  // namespace


int main() {
    char tmpl[] = "shared_files_lock_XXXXXX";
    char *dir = mkdtemp(tmpl);
    if (dir == nullptr) {
        std::cout << ":test-result: FAIL cannot create a temporary directory"
            << std::endl;
        return 1;
    }

    // Watchdog: a deadlock in write() ends the run (SIGALRM) instead of
    // hanging make check. Timers are not inherited by the forked children.
    alarm(60);

    const std::string d(dir);
    bool ok = true;
    ok = testInterruptedWait(d) && ok;
    ok = testThreadsOfOneProcess(d) && ok;

    unlink((d + "/interrupted.log").c_str());
    unlink((d + "/threads-alias.fifo").c_str());
    unlink((d + "/threads.fifo").c_str());
    rmdir(dir);
    return ok ? 0 : 1;
}
