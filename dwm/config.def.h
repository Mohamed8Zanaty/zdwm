/* See LICENSE. User settings are read from the session's validated projection. */
#define MODKEY Mod4Mask
static const int resizehints = 0;
static const int refreshrate = 120;
static const char *tags[] = {"1","2","3","4","5","6","7","8","9"};
static const char *fonts[] = {"monospace:size=11"};
static const char *satrquick[] = {"satr","quick",NULL};
static const char *satrgui[] = {"satr","gui",NULL};
static const char *termcmd[] = {"zdwm","launch","terminal",NULL};
static const Layout layouts[] = {
    {"[]=", tile}, {"><>", NULL}, {"[M]", monocle},
};
#include "bindings.h"

/* button definitions */
/* click can be ClkTagBar, ClkLtSymbol, ClkStatusText, ClkWinTitle, ClkClientWin, or ClkRootWin */
static Button buttons[] = {
	/* click                event mask      button          function        argument */
	{ ClkLtSymbol,          0,              Button1,        setlayout,      {0} },
	{ ClkLtSymbol,          0,              Button3,        setlayout,      {.v = &layouts[2]} },
	{ ClkWinTitle,          0,              Button2,        zoom,           {0} },
	{ ClkStatusText,        0,              Button2,        spawn,          {.v = termcmd } },
	{ ClkClientWin,         MODKEY,         Button1,        movemouse,      {0} },
	{ ClkClientWin,         MODKEY,         Button2,        togglefloating, {0} },
	{ ClkClientWin,         MODKEY,         Button3,        resizemouse,    {0} },
	{ ClkTagBar,            0,              Button1,        view,           {0} },
	{ ClkTagBar,            0,              Button3,        toggleview,     {0} },
	{ ClkTagBar,            MODKEY,         Button1,        tag,            {0} },
	{ ClkTagBar,            MODKEY,         Button3,        toggletag,      {0} },
};
