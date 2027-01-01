#ifndef PCC_SURFACE_H
#define PCC_SURFACE_H
#include <stdint.h>

/* The engine retains the callback and its surface through presentation.
 * Inputs remain borrowed only during the callback. Write a v1 mount batch
 * into the byte buffer at offset 64 and return zero on success. */
struct pcc_form_event {
    int64_t surface, revision, node, kind;
    const char *text;
    int64_t length, capacity, used;
    uint8_t batch[];
};
struct pcc_form_config {
    int64_t surface;
    int32_t (*dispatch)(struct pcc_form_event *);
};
struct pcc_form_config_v2 {
    struct pcc_form_config initial;
    int64_t flags;  /* 1 multiple windows, 2 stay open after last close */
};
#ifdef __cplusplus
extern "C" {
#endif
int32_t pcc_surface_present(const struct pcc_form_config *);
/* In multi-window mode kinds 3 and 4 create and release a surface.
 * A successful create returns its new handle in the surface field. */
int32_t pcc_surface_present_v2(const struct pcc_form_config_v2 *);
/* V3 keeps the v2 layout. Kinds 5 (UTF-8 command id), 7/8 (request
 * completion/cancellation with token in node), 10 (worker delivery)
 * and 11 (text drop) produce mount batches. Kind 6 copies the current
 * UTF-8 scene JSON into batch without advancing revision. Kind 9 asks
 * permission to close (0 permits, 1 vetoes). Kinds 12/13 notify the
 * original application of last close and reopen. Kind 14 requests a
 * new instance of a named scene by UTF-8 id. Kinds 15 and 16 report
 * gaining and losing keyboard focus for a live surface. Kind 17 delivers
 * a JSON batch of local file URLs and kind 18 reports enter/leave. The
 * target node is -1 for the whole window. Kind 19 opens a registered
 * panel using node as its parent surface, kind 20 asks the application
 * about quitting (zero permits), and kind 21 submits committed field text.
 * Roles 8..12 use kind 1 with the selected item's UTF-8 id. Kind 22
 * requests a tab close by UTF-8 id on role 12. Kinds 17, 18, 21 and
 * 22 return mount batches. Kind 23 moves a tab by JSON [id, target].
 * Kind 24 delivers a system URL to node -1. Kind 25 creates an independent
 * document from [registered scene id, payload] and returns a fresh handle.
 * Kind 26 asks the target tab group to detach a page by id. Kinds 23,
 * 24 and 26 return mount batches. */
int32_t pcc_surface_present_v3(const struct pcc_form_config_v2 *);
#ifdef __cplusplus
}
#endif
#endif
