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
#ifdef __cplusplus
extern "C" {
#endif
int32_t pcc_surface_present(const struct pcc_form_config *);
#ifdef __cplusplus
}
#endif
#endif
