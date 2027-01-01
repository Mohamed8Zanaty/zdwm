/* SPDX-License-Identifier: Zlib
 * zdwm changes to Zathura. The plugin ABI remains unchanged. */
#pragma once
#include "zathura.h"
void zdwm_init(zathura_t* z);
void zdwm_open(zathura_t* z);
void zdwm_detach(void);
bool zdwm_may_close(void);
bool zdwm_reload(void);
void zdwm_saved_path(zathura_document_t* doc, const char* path);
void zdwm_filter_page(zathura_page_t* page, zathura_document_t* filtered);
void zdwm_draw(zathura_t* z, ZathuraPageWidget* widget, zathura_page_t* page, cairo_t* cr, unsigned int rotation);
