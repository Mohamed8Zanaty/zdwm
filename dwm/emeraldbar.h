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

static void
emclick(int pos, unsigned int button)
{
    int i;
    char key[2] = {0,0};
    if (button < 1 || button > 5 || button == Button2) return;
    key[0]=(char)('0'+button);
    for (i=0; i<13; i++) {
        if (pos>=emleft[i] && pos<emright[i]) {
            const char *cmd[] = {"emerald-bar.py",emid[i],key,NULL};
            Arg a = {.v=cmd};
            spawn(&a);
            return;
        }
    }
}
