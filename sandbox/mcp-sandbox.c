/* mcp-sandbox: runs argv[1..] as UID/GID 1001 with no supplementary groups and no_new_privs.
 * The target is fixed at build time: no argument chooses the UID, so the file capabilities
 * (CAP_SETUID/CAP_SETGID) can never lead to UID 0. Exit 126 when a step fails. */
#define _GNU_SOURCE
#include <grp.h>
#include <stdio.h>
#include <sys/prctl.h>
#include <unistd.h>

#define SANDBOX_ID 1001

int main(int argc, char **argv) {
    if (argc < 2) {
        fputs("usage: mcp-sandbox <command> [args...]\n", stderr);
        return 126;
    }
    if (setgroups(0, NULL) || setresgid(SANDBOX_ID, SANDBOX_ID, SANDBOX_ID) ||
        setresuid(SANDBOX_ID, SANDBOX_ID, SANDBOX_ID) ||
        prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)) {
        perror("mcp-sandbox");
        return 126;
    }
    if (getuid() != SANDBOX_ID || geteuid() != SANDBOX_ID || getgid() != SANDBOX_ID) {
        fputs("mcp-sandbox: identity check failed\n", stderr);
        return 126;
    }
    execvp(argv[1], argv + 1);
    perror("mcp-sandbox: exec");
    return 126;
}
