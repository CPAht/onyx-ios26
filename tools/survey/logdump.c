#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/sysctl.h>
#include <unistd.h>

static int contains_ci(const char *hay, const char *needle) {
    size_t nl = strlen(needle);
    for (const char *p = hay; *p; p++) {
        size_t i = 0;
        while (i < nl && p[i] && (p[i] | 0x20) == (needle[i] | 0x20)) i++;
        if (i == nl) return 1;
    }
    return 0;
}

int main(int argc, char **argv) {
    int arg0 = 1;
    if (argc > 1 && strncmp(argv[1], "delay=", 6) == 0) { unsigned d = (unsigned)atoi(argv[1] + 6); if (d > 300) d = 300; sleep(d); arg0 = 2; }
    size_t len = 0;
    if (sysctlbyname("kern.annibale.loaderlog", NULL, &len, NULL, 0) != 0 || len == 0 || len > (4u << 20)) {
        fprintf(stderr, "logdump: kern.annibale.loaderlog unavailable (len=%zu)\n", len);
        return 1;
    }
    char *buf = malloc(len + 1);
    if (!buf) return 1;
    if (sysctlbyname("kern.annibale.loaderlog", buf, &len, NULL, 0) != 0) {
        fprintf(stderr, "logdump: read failed\n");
        return 1;
    }
    buf[len] = 0;
    printf("=== LOADERLOG %zu bytes ===\n", len);
    const char *filters[16]; int nf = 0;
    for (int i = arg0; i < argc && nf < 16; i++) filters[nf++] = argv[i];
    char *line = buf;
    for (size_t i = 0; i <= len; i++) {
        if (i == len || buf[i] == '\n') {
            buf[i] = 0;
            size_t ll = strlen(line);
            if (ll > 0) {
                int keep = (nf == 0);
                for (int f = 0; f < nf && !keep; f++) keep = contains_ci(line, filters[f]);
                if (keep) printf("%s\n", line);
            }
            line = buf + i + 1;
        }
    }
    printf("=== LOADERLOG END ===\n");
    return 0;
}
