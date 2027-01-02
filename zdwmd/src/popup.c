/* Keep Xlib structures and macros on their native side of the Rust boundary. */
#include <X11/Xatom.h>
#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <X11/extensions/Xrandr.h>
#include <X11/extensions/shape.h>
#include <cairo/cairo-xlib.h>
#include <stdlib.h>

typedef struct {
    Display *display;
    Window window;
    Colormap map;
    Pixmap frame;
    Atom opacity;
    int width, height;
} Popup;

Popup *popup_new(Display *d, int width, int height, cairo_surface_t **surface) {
    int screen = DefaultScreen(d);
    Window root = DefaultRootWindow(d);
    XVisualInfo info;
    int depth = DefaultDepth(d, screen);
    Visual *visual = DefaultVisual(d, screen);
    if (XMatchVisualInfo(d, screen, 32, TrueColor, &info)) {
        visual = info.visual;
        depth = info.depth;
    }
    Popup *p = calloc(1, sizeof *p);
    if (!p) return NULL;
    p->display = d;
    p->width = width;
    p->height = height;
    p->map = XCreateColormap(d, root, visual, AllocNone);
    XSetWindowAttributes attrs = {
        .override_redirect = True, .colormap = p->map, .border_pixel = 0, .background_pixel = 0,
    };
    p->window = XCreateWindow(d, root, 0, 0, width, height, 0, depth, InputOutput, visual,
        CWOverrideRedirect | CWColormap | CWBorderPixel | CWBackPixel, &attrs);
    XStoreName(d, p->window, "Emerald OSD");
    XWMHints hints = { .flags = InputHint, .input = False };
    XSetWMHints(d, p->window, &hints);
    Atom type = XInternAtom(d, "_NET_WM_WINDOW_TYPE_NOTIFICATION", False);
    XChangeProperty(d, p->window, XInternAtom(d, "_NET_WM_WINDOW_TYPE", False),
        XA_ATOM, 32, PropModeReplace, (unsigned char *)&type, 1);
    XShapeCombineRectangles(d, p->window, ShapeInput, 0, 0, NULL, 0, ShapeSet, Unsorted);
    p->opacity = XInternAtom(d, "_NET_WM_WINDOW_OPACITY", False);
    p->frame = XCreatePixmap(d, root, width, height, depth);
    *surface = cairo_xlib_surface_create(d, p->frame, visual, width, height);
    return p;
}

void popup_position(Popup *p, int scale) {
    Display *d = p->display;
    Window root = DefaultRootWindow(d), child, returned;
    int screen = DefaultScreen(d), x, y, local_x, local_y;
    int left = 0, top = 0, width = DisplayWidth(d, screen), height = DisplayHeight(d, screen);
    int major, minor, count;
    unsigned mask;
    if (XQueryPointer(d, root, &returned, &child, &x, &y, &local_x, &local_y, &mask) &&
        XRRQueryVersion(d, &major, &minor) && (major > 1 || (major == 1 && minor >= 5))) {
        XRRMonitorInfo *monitors = XRRGetMonitors(d, root, True, &count);
        for (int i = 0; monitors && i < count; i++) {
            XRRMonitorInfo *m = &monitors[i];
            if (x >= m->x && y >= m->y && x < m->x + m->width && y < m->y + m->height) {
                left = m->x;
                top = m->y;
                width = m->width;
                height = m->height;
                break;
            }
        }
        if (monitors) XRRFreeMonitors(monitors);
    }
    XMoveWindow(d, p->window, left + (width - p->width) / 2, top + height - 164 * scale);
}

void popup_present(Popup *p, unsigned long opacity, int redraw, int show) {
    Display *d = p->display;
    if (redraw) {
        XSetWindowBackgroundPixmap(d, p->window, p->frame);
        XClearWindow(d, p->window);
    }
    XChangeProperty(d, p->window, p->opacity, XA_CARDINAL, 32, PropModeReplace,
                    (unsigned char *)&opacity, 1);
    if (show) XMapRaised(d, p->window);
    XFlush(d);
}

void popup_hide(Popup *p) {
    XUnmapWindow(p->display, p->window);
    XFlush(p->display);
}

void popup_free(Popup *p) {
    XDestroyWindow(p->display, p->window);
    XFreePixmap(p->display, p->frame);
    XFreeColormap(p->display, p->map);
    free(p);
}
