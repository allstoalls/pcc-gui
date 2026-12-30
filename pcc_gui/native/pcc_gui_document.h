#ifndef PCC_GUI_DOCUMENT_H
#define PCC_GUI_DOCUMENT_H
#include <stdint.h>
/* Immutable t2-browser-presentation-v1 data, principal boxes, opt-in input.
 * Main thread only. Failed validation retains the previous document. */
int32_t pcc_gui_document_present(void *window, const uint8_t *json,
                                 uint64_t size);
/* Same document validation. Opt one password node into native editing, or
 * pass -1 for none. A hidden or disabled node has no active editor. */
int32_t pcc_gui_document_present_with_password(void *window, const uint8_t *json,
                                               uint64_t size, int64_t node);
/* One coalesced UTF-16LE replacement, up to 4096 code units. Returns its
 * node index, or -1 when no edit is pending. Never exposes text via frames. */
int64_t pcc_gui_document_take_password_edit(void *window, uint8_t *bytes,
                                            uint32_t capacity, uint32_t *length);
/* Consume the same replacement with two UTF-16 offsets from the same
 * field editor. The end is exclusive. Neither offset appears in a frame. */
int64_t pcc_gui_document_take_password_selection(void *window, uint8_t *bytes,
    uint32_t capacity, uint32_t *length, uint32_t *start, uint32_t *end);
/* Per-presented-frame, opt-in button activation. Main thread only.
 * A newly presented view has no enabled buttons and no pending click. */
int32_t pcc_gui_document_enable_button(void *window, int64_t node);
int64_t pcc_gui_document_take_click(void *window);
/* Live document events. Activation and committed UTF-16 text are addressed
 * to DOM indexes. Bind focus after each renderer acknowledgement. */
enum {
  PCCDocumentTick = 0, PCCDocumentActivate = 1, PCCDocumentInsert = 2,
  PCCDocumentBackspace = 3, PCCDocumentEnter = 4, PCCDocumentLineBreak = 5,
  PCCDocumentClose = 6, PCCDocumentFocus = 7, PCCDocumentBlur = 8
};
int32_t pcc_gui_document_bind_events(void *window, int64_t focus);
int64_t pcc_gui_document_take_event(void *window, uint32_t *kind, uint8_t *bytes,
                                    uint32_t capacity, uint32_t *length);
int32_t pcc_gui_document_status(void *window, const char *message);
/* Set whether the click activating the window also reaches this document. */
int32_t pcc_gui_document_first_mouse(void *window, int32_t accept);
int32_t pcc_gui_document_rect(void *window, int64_t node, double *xywh);
/* Axis mask 1 sets x, 2 sets y and 0 only reads. Return the current
 * scroll width, height and clamped x and y offsets in CSS pixels. */
int32_t pcc_gui_document_scroll(void *window, int64_t node, uint32_t axes,
                                double x, double y, double *result);
/* UTF-16 offsets in one Text node, using the painted Core Text runs. */
int32_t pcc_gui_document_text_rect(void *window, int64_t node, uint32_t start,
                                   uint32_t end, double *xywh);
/* A connected text node with a painted range in the visible viewport.
 * Unlike geometry, this includes inherited visibility and ancestor clips. */
int32_t pcc_gui_document_visible_text(void *window, int64_t node);
/* A connected principal box in the viewport, regardless of enabled state. */
int32_t pcc_gui_document_visible_box(void *window, int64_t node);
/* The current principal box in CSS pixels. The renderer and geometry
 * queries share the same layout pass, including the current view bounds. */
typedef struct {
  double x, y, width, height;
  double left, top, right, bottom;
  double content_width, content_height, client_width, client_height;
  double column_gap, scale;
} PCCDocumentBox;
int32_t pcc_gui_document_measure(void *window, int64_t node, PCCDocumentBox *box);
int64_t pcc_gui_document_node_count(void *window);
#ifdef __OBJC__
@class NSDictionary;
/* Geometry and resolved type and paint data for the last AppKit document. */
NSDictionary *pcc_gui_document_layout_observation(void *window);
#endif
#endif
