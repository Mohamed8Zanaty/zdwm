/* Emerald: positional fields, fixed command IDs. Root text is never executed. */
static int emleft[13], emright[13], emstart;
static const char *emid[] = {"cpu","ram","temp","wifi","bt","volume","light","battery","keys","music","bell","clock","power"};

static int
emdraw(Monitor *m, int from)
{
    int i, j, slot, n = 0, x = m->ww, left = from + bh + 1, width, pad;
    char buf[sizeof stext], *parts[13], *p;
    memset(emleft, 0, sizeof emleft);
    memset(emright, 0, sizeof emright);
    snprintf(buf, sizeof buf, "%s", stext);
    p = buf;
    if (!strncmp(p,"ZB1|",4)) {
        p += 4;
        while (n < 13 && p && *p) {
            parts[n++] = p;
            p = strchr(p,'|');
            if (p) *p++ = 0;
        }
    }
    if (n != 13) {
        width = MIN((int)TEXTW(stext), MAX(0, x-left));
        if (width) drw_text(drw,x-width,0,width,bh,lrpad/2,stext,0);
        emstart=x-width;
        return width;
    }
    pad = prefs.pad;
    for (slot=prefs.nmods-1; slot>=0; slot--) {
        i=prefs.order[slot];
        p=parts[i];
        if (*p<'0' || *p>'8' || !p[1]) continue;
        j=*p++-'0';
        width=(int)TEXTW(p)-lrpad+2*pad;
        if (width > x-left) continue;
        emright[i]=x;
        x-=width;
        emleft[i]=x;
        drw_setscheme(drw,scheme[8+j]);
        drw_text(drw,x,0,width,bh,pad,p,0);
    }
    drw_setscheme(drw,scheme[SchemeNorm]);
    emstart=x;
    return m->ww-x;
}

#include <sys/socket.h>
#include <sys/un.h>

/* Match zdwmd's per-session datagram address. Never wait for the daemon in dwm. */
static int
emsend(const char *command)
{
    const char *session = getenv("ZDWM_SOCKET"), *display = getenv("DISPLAY");
    const char *dir = getenv("XDG_RUNTIME_DIR"), *slash;
    struct sockaddr_un addr = {.sun_family = AF_UNIX};
    int fd, size, error;
    ssize_t sent;
    if (!display || !*display || strchr(display, '/')) return 0;
    if (session && (slash = strrchr(session, '/')))
        size = snprintf(addr.sun_path, sizeof addr.sun_path, "%.*s/zdwmd-%s",
                        (int)(slash-session), session, display);
    else if (dir && *dir)
        size = snprintf(addr.sun_path, sizeof addr.sun_path, "%s/zdwmd-%s", dir, display);
    else return 0;
    if (size < 0 || (size_t)size >= sizeof addr.sun_path) return 0;
    fd = socket(AF_UNIX, SOCK_DGRAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
    if (fd < 0) return 0;
    sent = sendto(fd, command, strlen(command), 0, (struct sockaddr *)&addr, sizeof addr);
    error = errno;
    close(fd);
    if (sent >= 0) return 1;
    if (error == EAGAIN) {
        const char *retry[] = {"zdwmd", "send", command, NULL};
        Arg a = {.v=retry};
        spawn(&a);
        return 1;
    }
    return 0;
}

static void
media(const Arg *arg)
{
    const char *const *args = arg->v;
    if (!emsend(args[1])) spawn(arg);
}

static const char *
emaction(const char *key, unsigned button)
{
    if (!strcmp(key, "volume"))
        return button == 3 ? "mute" : button == 4 ? "vol-up" : button == 5 ? "vol-down" : NULL;
    if (!strcmp(key, "light"))
        return button == 4 ? "bright-up" : button == 5 ? "bright-down" : NULL;
    if (!strcmp(key, "music"))
        return button == 3 ? "music-toggle" : button == 4 ? "music-previous" : button == 5 ? "music-next" : NULL;
    if (!strcmp(key, "bell") && button == 3) return "quiet";
    if (!strcmp(key, "keys") && button == 1) return "keyboard";
    return NULL;
}

static void
emclick(int pos, unsigned int button)
{
    int i;
    char key[2] = {0,0};
    if (button < 1 || button > 5 || button == Button2) return;
    key[0]=(char)('0'+button);
    for (i=0; i<13; i++) {
        if (pos>=emleft[i] && pos<emright[i]) {
            const char *action = emaction(emid[i], button);
            if (action && emsend(action)) return;
            const char *cmd[] = {"emerald-bar.py",emid[i],key,NULL};
            Arg a = {.v=cmd};
            spawn(&a);
            return;
        }
    }
}
