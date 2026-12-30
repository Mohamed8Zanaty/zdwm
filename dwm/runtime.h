/* The root property is a wakeup only. All data comes from our private file.
 * Parse into a temporary structure before changing any grabs or X resources. */
typedef struct {
    int border, snap, bar, top, master, masters, layout, inner, outer, smart,
        padding, hide, pinned, indicator, height, pad, follow, center, floating,
        fullscreen, title, symbol, previews, touch, alt, pertag;
    int taglayout[9], order[13], nmods;
    int pickerwidth, pickerheight, pickercenter;
    unsigned int nrules, count;
    Rule rules[64];
    char classes[64][256], labels[9][32], font[320], palette[17][3][8], revision[65];
    Key bindings[LENGTH(defaults)+MAXCUSTOM];
} Preferences;
static Preferences prefs;
static const char *colors[17][3];
static Key *keys=prefs.bindings;
static unsigned int nkeys;
static Atom reloadatom, ackatom;

static void
customlaunch(const Arg *arg)
{
    char index[16];
    const char *cmd[]={"zdwm","custom",index,NULL};
    Arg a={.v=cmd};
    snprintf(index,sizeof index,"%u",arg->ui);
    spawn(&a);
}

static int
parseprefs(FILE *f, Preferences *p)
{
    unsigned int i,j;
    int *options[]={&p->border,&p->snap,&p->bar,&p->top,&p->master,&p->masters,
        &p->layout,&p->inner,&p->outer,&p->smart,&p->padding,&p->hide,&p->pinned,
        &p->indicator,&p->height,&p->pad,&p->follow,&p->center,&p->floating,
        &p->fullscreen,&p->title,&p->symbol,&p->previews,&p->touch,&p->alt};
    const int max[]={10,100,1,1,90,9,2,60,80,1,40,1,511,2,64,18,1,1,1,1,1,1,1,1,1};
    if (fscanf(f,"ZDWM2 %64[0123456789abcdef]",p->revision)!=1) return 0;
    for(i=0;i<LENGTH(options);i++)
        if(fscanf(f,"%4d",options[i])!=1 || *options[i]<0 || *options[i]>max[i]) return 0;
    if(p->height<24 || p->master<10 || fscanf(f," %319[^\n]",p->font)!=1) return 0;
    for(i=0;i<9;i++) {
        if(fscanf(f,"%2d %31s",&p->taglayout[i],p->labels[i])!=2 ||
           p->taglayout[i]<0 || p->taglayout[i]>3) return 0;
        if(p->taglayout[i]) p->pertag=1;
    }
    for(i=0;i<LENGTH(colors);i++) for(j=0;j<3;j++) {
        char *s=p->palette[i][j];
        if(fscanf(f," %7[#0123456789abcdefABCDEF]",s)!=1 || strlen(s)!=7 ||
           *s!='#' || strchr(s+1,'#')) return 0;
    }
    if(fscanf(f,"%3d",&p->nmods)!=1 || p->nmods<0 || p->nmods>13) return 0;
    for(int k=0;k<p->nmods;k++)
        if(fscanf(f,"%3d",&p->order[k])!=1 || p->order[k]<0 || p->order[k]>12) return 0;
    if(fscanf(f,"%3u",&p->nrules)!=1 || p->nrules>LENGTH(p->rules)) return 0;
    for(i=0;i<p->nrules;i++) {
        Rule *r=p->rules+i;
        if(fscanf(f,"%4u%2d%3d %255[^\n]",&r->tags,&r->isfloating,&r->monitor,p->classes[i])!=4
           || r->tags>511 || r->isfloating<0 || r->isfloating>1) return 0;
    }
    if(fscanf(f,"%4u",&p->count)!=1 || p->count<LENGTH(defaults) || p->count>LENGTH(p->bindings)) return 0;
    for(i=0;i<p->count;i++) {
        Key *k=p->bindings+i;
        if(i>=LENGTH(defaults)) {
            k->func=customlaunch;
            k->arg.ui=i-LENGTH(defaults);
        }
        if(fscanf(f,"%3u%10lu",&k->mod,&k->keysym)!=2 || (k->mod & ~77U)) return 0;
    }
    if(fscanf(f," %u",&i)!=1 || i!=2026) return 0;
    /* Earlier ZDWM2 projections end here. */
    int n=fscanf(f," %3d %3d %1d",&p->pickerwidth,&p->pickerheight,&p->pickercenter);
    return n==EOF || (n==3 && p->pickerwidth>=30 && p->pickerwidth<=100
        && p->pickerheight>=30 && p->pickerheight<=100
        && (p->pickercenter==0 || p->pickercenter==1));
}

static int
readprefs(void)
{
    Preferences p={.border=2,.snap=32,.bar=1,.top=1,.master=55,.masters=1,
        .inner=10,.outer=10,.smart=1,.hide=1,.pinned=1,.height=32,.pad=7,
        .follow=1,.center=1,.fullscreen=1,.symbol=1,.previews=1,.touch=1,
        .pickerwidth=70,.pickerheight=65,.pickercenter=1,
        .count=LENGTH(defaults),.nmods=13};
    unsigned int i,j;
    const char *path=getenv("ZDWM_WM_CONFIG");
    memcpy(p.bindings,defaults,sizeof defaults);
    reloadatom=XInternAtom(dpy,"_ZDWM_RELOAD",False);
    ackatom=XInternAtom(dpy,"_ZDWM_REVISION",False);
    if(path) {
        FILE *f=fopen(path,"r");
        int valid=f && parseprefs(f,&p);
        if(f) fclose(f);
        if(!valid) {
            fputs("zdwm: invalid settings projection\n",stderr);
            return 0;
        }
    } else {
        for(i=0;i<9;i++) snprintf(p.labels[i],32,"%u",i+1);
        for(i=0;i<13;i++) p.order[i]=i;
        strcpy(p.font,"monospace:size=11");
        for(i=0;i<LENGTH(colors);i++) {
            strcpy(p.palette[i][0],i?"#34D399":"#E6F4EF");
            strcpy(p.palette[i][1],i==2?"#16483B":"#0B1412");
            strcpy(p.palette[i][2],i?"#34D399":"#24332F");
        }
    }
    prefs=p;
    for(i=0;i<LENGTH(colors);i++) for(j=0;j<3;j++) colors[i][j]=prefs.palette[i][j];
    for(i=0;i<9;i++) tags[i]=prefs.labels[i];
    for(i=0;i<prefs.nrules;i++) prefs.rules[i].class=prefs.classes[i];
    for(i=0;i<LENGTH(buttons);i++)
        if(buttons[i].mask) buttons[i].mask=prefs.alt?Mod1Mask:Mod4Mask;
    fonts[0]=prefs.font;
    nkeys=prefs.count;
    return 1;
}

static const Layout *
initiallayout(Monitor *m)
{
    unsigned int i;
    for(i=0;i<9;i++)
        if(m->tagset[m->seltags]==(1u<<i) && prefs.taglayout[i])
            return layouts+prefs.taglayout[i]-1;
    return layouts+prefs.layout;
}

static void
ackprefs(void)
{
    XChangeProperty(dpy,root,ackatom,XA_STRING,8,PropModeReplace,
        (unsigned char *)prefs.revision,strlen(prefs.revision));
}

static void
reloadprefs(void)
{
    Monitor *m;
    Client *c;
    unsigned int i;
    Fnt *previous=drw->fonts;
    Preferences old=prefs;
    if(!readprefs()) return;
    if(drw_fontset_create(drw,fonts,LENGTH(fonts))) drw_fontset_free(previous);
    else drw->fonts=previous;
    lrpad=drw->fonts->h;
    bh=MAX((int)drw->fonts->h+6,prefs.height);
    drw_resize(drw,sw,bh);
    for(i=0;i<LENGTH(colors);i++) {
        drw_scm_free(drw,scheme[i],3);
        scheme[i]=drw_scm_create(drw,colors[i],3);
    }
    drw_setscheme(drw,scheme[SchemeNorm]);
    for(m=mons;m;m=m->next) {
        if(old.bar!=prefs.bar) m->showbar=prefs.bar;
        m->topbar=prefs.top;
        if(old.master!=prefs.master) m->mfact=prefs.master/100.f;
        if(old.masters!=prefs.masters) m->nmaster=prefs.masters;
        if(old.layout!=prefs.layout || memcmp(old.taglayout,prefs.taglayout,sizeof old.taglayout))
            m->lt[m->sellt]=initiallayout(m);
        updatebarpos(m);
        XMoveResizeWindow(dpy,m->barwin,m->wx,m->by,m->ww,bh);
        for(c=m->clients;c;c=c->next) {
            if(c->isfullscreen) c->oldbw=prefs.border;
            else XSetWindowBorderWidth(dpy,c->win,c->bw=prefs.border);
            XSetWindowBorder(dpy,c->win,scheme[c==selmon->sel][ColBorder].pixel | 0xff000000UL);
            grabbuttons(c,c==selmon->sel);
        }
    }
    grabkeys();
    arrange(NULL);
    drawbars();
    ackprefs();
}
