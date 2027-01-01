/* SPDX-License-Identifier: Zlib
 * Altered Zathura for zdwm. Each Zathura process owns one document view.
 * Only the GTK thread enters Python. The normal renderer never calls Python. */
#include <Python.h>
#include <pygobject.h>
#include <py3cairo.h>
#include <girara-gtk/statusbar.h>
#include <girara-gtk/session.h>
#include <sys/stat.h>
#include "zdwm.h"
#include "callbacks.h"
#include "document.h"
#include "document-widget.h"
#include "page.h"
#include "page-widget.h"

static zathura_t* reader;
static PyObject* session;
static bool editing;
static bool busy;
static struct stat opened;
static guint recovery;

static PyObject* status(PyObject* self G_GNUC_UNUSED, PyObject* args) {
  int dirty, active;
  const char* path = NULL;
  if (!PyArg_ParseTuple(args, "pp|z", &dirty, &active, &path))
    return NULL;
  editing = active;
  if (path) {
    /* The backend holds the original inode. Keep its surfaces, the live
     * adjustments and the edit history. Retarget monitor and file metadata. */
    zdwm_saved_path(reader->document, path);
    stat(path, &opened);
    g_clear_object(&reader->file_monitor.monitor);
    reader->file_monitor.monitor = zathura_filemonitor_new(path, ZATHURA_FILEMONITOR_GLIB);
    if (reader->file_monitor.monitor) {
      g_signal_connect(reader->file_monitor.monitor, "reload-file", G_CALLBACK(cb_file_monitor), reader->ui.session);
      zathura_filemonitor_start(reader->file_monitor.monitor);
    }
    g_autofree char* title = get_formatted_filename(reader, false);
    girara_set_window_title(reader->ui.session, title);
  }
  g_autofree char* name  = get_formatted_filename(reader, true);
  g_autofree char* label = g_strconcat(dirty ? "* " : "", name, NULL);
  girara_statusbar_item_set_text(reader->ui.statusbar.file, label);
  Py_RETURN_NONE;
}

static PyObject* redraw(PyObject* self G_GNUC_UNUSED, PyObject* args) {
  unsigned int index;
  const char* source = NULL;
  if (!PyArg_ParseTuple(args, "I|s", &index, &source))
    return NULL;
  ZathuraPageWidget* widget = zathura_document_widget_get_page(reader->ui.document_widget, index);
  if (source) {
    /* A pre-existing mark is baked into the plugin surface. Re-render
     * only this page through the same plugin with its Annots filtered. */
    zathura_document_t* filtered = *source ? zathura_document_open(reader, source, NULL, NULL, NULL) : NULL;
    if (*source && !filtered)
      return PyErr_Format(PyExc_RuntimeError, "Cannot filter page %u", index + 1);
    zdwm_filter_page(zathura_document_get_page(reader->document, index), filtered);
    if (widget) {
      zathura_page_widget_clear_thumbnail(widget);
      zathura_page_widget_sync_size(widget, false);
    }
  }
  if (widget)
    gtk_widget_queue_draw(gtk_widget_get_first_child(GTK_WIDGET(widget)));
  Py_RETURN_NONE;
}

static PyMethodDef methods[] = {
    {"status", status, METH_VARARGS, NULL}, {"redraw", redraw, METH_VARARGS, NULL}, {NULL, NULL, 0, NULL}};

static bool start_python(void) {
  static bool initialized;
  if (Py_IsInitialized())
    return initialized;
  PyConfig config;
  PyConfig_InitIsolatedConfig(&config);
  config.install_signal_handlers = 0;
  config.write_bytecode          = 0;
  PyStatus result                = Py_InitializeFromConfig(&config);
  PyConfig_Clear(&config);
  if (PyStatus_Exception(result))
    return false;
  /* Resolve the immutable release, even across upgrades. No cwd, user
   * site, document directory or inherited PYTHONPATH in the import path. */
  g_autofree char* exe   = g_file_read_link("/proc/self/exe", NULL);
  g_autofree char* bin   = g_path_get_dirname(exe);
  g_autofree char* root  = g_path_get_dirname(bin);
  g_autofree char* local = g_build_filename(g_get_user_data_dir(), "zdwm", "python", NULL);
  PyObject* paths        = PySys_GetObject("path");
  PyObject* package      = PyUnicode_DecodeFSDefault(root);
  PyObject* deps         = PyUnicode_DecodeFSDefault(local);
  PyList_Insert(paths, 0, package);
  PyList_Append(paths, deps);
  Py_DECREF(package);
  Py_DECREF(deps);
  PyObject* module = PyImport_AddModule("_zdwm");
  bool ok          = module && PyModule_AddFunctions(module, methods) == 0 && import_cairo() == 0;
  PyObject* gi     = ok ? pygobject_init(3, 0, 0) : NULL;
  ok               = gi != NULL;
  Py_XDECREF(gi);
  if (PyErr_Occurred())
    PyErr_Print();
  initialized = ok;
  PyEval_SaveThread();
  return ok;
}

static bool attach(void) {
  if (session)
    return true;
  if (!reader->document || reader->sync.replacement || busy)
    return false;
  const char* path = zathura_document_get_path(reader->document);
  struct stat now;
  if (!path || zathura_document_get_uri(reader->document) || stat(path, &now) || !S_ISREG(now.st_mode) ||
      opened.st_dev != now.st_dev || opened.st_ino != now.st_ino || opened.st_mtim.tv_sec != now.st_mtim.tv_sec ||
      opened.st_mtim.tv_nsec != now.st_mtim.tv_nsec) {
    girara_notify(reader->ui.session, GIRARA_WARNING, "Open or reload a local PDF before editing.");
    return false;
  }
  if (!start_python()) {
    girara_notify(reader->ui.session, GIRARA_ERROR, "Check the GTK and Python annotation dependencies.");
    return false;
  }
  PyGILState_STATE gil = PyGILState_Ensure();
  PyObject* module     = PyImport_ImportModule("zdwm.pdf_editor");
  if (module) {
    session = PyObject_CallMethod(module, "Session", "NNs", pygobject_new(G_OBJECT(reader->ui.session->gtk.window)),
                                  pygobject_new(G_OBJECT(reader->ui.view)), path);
    Py_DECREF(module);
  }
  if (!session) {
    PyObject* error   = PyErr_GetRaisedException();
    PyObject* message = error ? PyObject_Str(error) : NULL;
    girara_notify(reader->ui.session, GIRARA_ERROR, "%s", message ? PyUnicode_AsUTF8(message) : "Cannot edit PDF");
    Py_XDECREF(message);
    Py_XDECREF(error);
  }
  PyGILState_Release(gil);
  return session != NULL;
}

static bool finish(PyObject* result, PyGILState_STATE gil) {
  int handled = result ? PyObject_IsTrue(result) : 0;
  Py_XDECREF(result);
  if (PyErr_Occurred())
    PyErr_Print();
  PyGILState_Release(gil);
  return handled > 0;
}

static gboolean restore(gpointer data G_GNUC_UNUSED) {
  recovery = 0;
  if (attach()) {
    PyGILState_STATE gil = PyGILState_Ensure();
    finish(PyObject_CallMethod(session, "recover", NULL), gil);
  }
  return G_SOURCE_REMOVE;
}

void zdwm_open(zathura_t* z) {
  const char* path = zathura_document_get_path(z->document);
  if (!path || stat(path, &opened))
    return;
  g_autofree char* resolved = realpath(path, NULL);
  if (!resolved)
    return;
  g_autofree char* key    = g_compute_checksum_for_string(G_CHECKSUM_SHA256, resolved, -1);
  g_autofree char* folder = g_build_filename(g_get_user_state_dir(), "zdwm", "pdf", "recovery", key, NULL);
  if (g_file_test(folder, G_FILE_TEST_IS_DIR))
    recovery = g_idle_add(restore, NULL);
}

void zdwm_detach(void) {
  g_clear_handle_id(&recovery, g_source_remove);
  if (!session)
    return;
  editing              = false;
  PyGILState_STATE gil = PyGILState_Ensure();
  PyObject* result     = PyObject_CallMethod(session, "dispose", NULL);
  Py_CLEAR(session);
  PyGC_Collect();
  finish(result, gil);
}

static bool allow(const char* method) {
  if (busy)
    return false;
  if (!session)
    return true;
  busy                 = true;
  PyGILState_STATE gil = PyGILState_Ensure();
  bool answer          = finish(PyObject_CallMethod(session, method, NULL), gil);
  busy                 = false;
  return answer;
}

bool zdwm_reload(void) {
  return allow("reload");
}
bool zdwm_may_close(void) {
  return allow("confirm");
}

void zdwm_draw(zathura_t* z, ZathuraPageWidget* widget, zathura_page_t* page, cairo_t* cr, unsigned int rotation) {
  if (!session || zathura_page_get_document(page) != z->document)
    return;
  PyGILState_STATE gil = PyGILState_Ensure();
  cairo_save(cr);
  if (rotation == 90 || rotation == 180)
    cairo_translate(cr, gtk_widget_get_width(GTK_WIDGET(widget)), 0);
  if (rotation == 270 || rotation == 180)
    cairo_translate(cr, 0, gtk_widget_get_height(GTK_WIDGET(widget)));
  cairo_rotate(cr, rotation * G_PI / 180.);
  double scale = zathura_page_widget_get_scale(widget);
  cairo_scale(cr, scale, scale);
  finish(PyObject_CallMethod(session, "draw", "INdd", zathura_page_get_index(page),
                             PycairoContext_FromContext(cairo_reference(cr), &PycairoContext_Type, NULL),
                             zathura_page_get_width(page), zathura_page_get_height(page)),
         gil);
  cairo_restore(cr);
}

static gboolean key(GtkEventControllerKey* ctrl G_GNUC_UNUSED, guint code, guint hardware G_GNUC_UNUSED,
                    GdkModifierType state, gpointer data G_GNUC_UNUSED) {
  if (busy || !reader->document || reader->sync.replacement || !gtk_widget_get_mapped(reader->ui.view))
    return FALSE;
  bool control = state & GDK_CONTROL_MASK;
  if (control && gdk_keyval_to_lower(code) == GDK_KEY_q) {
    gtk_window_close(GTK_WINDOW(reader->ui.session->gtk.window));
    return TRUE;
  }
  if (!editing && code != GDK_KEY_F8 && !(control && gdk_keyval_to_lower(code) == GDK_KEY_s))
    return FALSE;
  if (!attach())
    return TRUE;
  PyGILState_STATE gil = PyGILState_Ensure();
  return finish(PyObject_CallMethod(session, "key", "II", code, state), gil);
}

static void released(GtkEventControllerKey* ctrl G_GNUC_UNUSED, guint code, guint hardware G_GNUC_UNUSED,
                     GdkModifierType state G_GNUC_UNUSED, gpointer data G_GNUC_UNUSED) {
  if (session && code == GDK_KEY_space) {
    PyGILState_STATE gil = PyGILState_Ensure();
    finish(PyObject_CallMethod(session, "release_space", NULL), gil);
  }
}

static gboolean pointer(GtkEventController* ctrl G_GNUC_UNUSED, GdkEvent* event, gpointer data G_GNUC_UNUSED) {
  if (!editing || busy || reader->sync.replacement)
    return FALSE;
  GdkEventType type = gdk_event_get_event_type(event);
  if (type != GDK_BUTTON_PRESS && type != GDK_BUTTON_RELEASE && type != GDK_MOTION_NOTIFY)
    return FALSE;
  guint button = type == GDK_MOTION_NOTIFY ? 0 : gdk_button_event_get_button(event);
  if (button > 2)
    return FALSE;
  double x, y, u = 0, v = 0, w = 1, h = 1, pressure = -1, scale = 1;
  if (!gdk_event_get_position(event, &x, &y))
    return FALSE;
  GtkWidget* window = reader->ui.session->gtk.window;
  GtkWidget* hit    = gtk_widget_pick(window, x, y, GTK_PICK_DEFAULT);
  while (hit && !ZATHURA_IS_PAGE_WIDGET(hit))
    hit = gtk_widget_get_parent(hit);
  int index               = -1;
  graphene_point_t origin = GRAPHENE_POINT_INIT(x, y), local;
  if (hit && gtk_widget_compute_point(window, hit, &origin, &local)) {
    ZathuraPageWidget* widget = ZATHURA_PAGE_WIDGET(hit);
    zathura_page_t* page      = zathura_page_widget_get_page(widget);
    index                     = zathura_page_get_index(page);
    w                         = zathura_page_get_width(page);
    h                         = zathura_page_get_height(page);
    scale                     = zathura_page_widget_get_scale(widget);
    zathura_page_widget_point_to_page(widget, local.x, local.y, &u, &v);
  }
  if (gdk_event_get_device_tool(event) && !gdk_event_get_axis(event, GDK_AXIS_PRESSURE, &pressure))
    pressure = -1;
  const char* action   = type == GDK_BUTTON_PRESS ? "press" : type == GDK_BUTTON_RELEASE ? "release" : "move";
  PyGILState_STATE gil = PyGILState_Ensure();
  return finish(
      PyObject_CallMethod(session, "pointer", "siiddddddddi", action, button, index, x, y, u, v, w, h, pressure,
                          scale, (int)(gdk_event_get_modifier_state(event) & GDK_SHIFT_MASK)), gil);
}

void zdwm_init(zathura_t* z) {
#ifdef WITH_SANDBOX
  return;
#endif
  reader                       = z;
  GtkEventController* keyboard = gtk_event_controller_key_new();
  gtk_event_controller_set_propagation_phase(keyboard, GTK_PHASE_CAPTURE);
  g_signal_connect(keyboard, "key-pressed", G_CALLBACK(key), NULL);
  g_signal_connect(keyboard, "key-released", G_CALLBACK(released), NULL);
  gtk_widget_add_controller(z->ui.session->gtk.view, keyboard);
  GtkEventController* mouse = gtk_event_controller_legacy_new();
  gtk_event_controller_set_propagation_phase(mouse, GTK_PHASE_CAPTURE);
  g_signal_connect(mouse, "event", G_CALLBACK(pointer), NULL);
  gtk_widget_add_controller(z->ui.view, mouse);
}
