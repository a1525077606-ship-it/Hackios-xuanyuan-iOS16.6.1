#include "efi.h"

#ifdef HANDOFF_UFS20G81
#include "ufs20g81-profile.h"
#define PAYLOAD_CMDLINE UFS20G81_EXPECTED_CMDLINE
#else
#define PAYLOAD_CMDLINE "cpus=1"
#endif

#define XNUP_MAGIC 0x50554e58u
#define XNUP_MAX_BYTES (63ULL << 20)

#ifdef RAM_ONLY_HANDOFF
efi_status EFIAPI xnup_handoff(efi_handle handle, efi_system_table *system, uint64_t address);
#endif
#define EFI_COMPROMISED_DATA (EFI_ERROR_BIT | 33)
#define EFI_NOT_FOUND (EFI_ERROR_BIT | 14)

struct xnup_header {
    uint32_t magic;
    uint32_t size;
};

struct xnup_entry {
    char name[16];
    uint32_t size;
    uint32_t reserved;
};

static int name_is(const char field[16], const char *value)
{
    for (unsigned i = 0; i < 16; ++i) {
        if (field[i] != value[i])
            return 0;
        if (!value[i])
            return 1;
    }
    return 0;
}

static int valid_payload(const uint8_t *data, uint64_t size)
{
    const struct xnup_header *header = (const void *)data;
    if (header->magic != XNUP_MAGIC || header->size != size - sizeof(*header))
        return 0;

    uint64_t offset = sizeof(*header);
    int kernel = 0;
    int ramdisk = 0;
    int cmdline = 0;
    int version = 0;
    while (size - offset >= sizeof(struct xnup_entry)) {
        const struct xnup_entry *entry = (const void *)(data + offset);
        offset += sizeof(*entry);
        if (entry->reserved)
            return 0;
        if (!entry->name[0])
            return !entry->size && offset == size && kernel && ramdisk && cmdline && version;
        uint64_t padded = ((uint64_t)entry->size + 15) & ~15ULL;
        if (padded > size - offset)
            return 0;
        if (name_is(entry->name, "kernel")) {
            if (kernel || entry->size < 4 || *(const uint32_t *)(data + offset) != 0xfeedfacf)
                return 0;
            kernel = 1;
        } else if (name_is(entry->name, "ramdisk")) {
            if (ramdisk || !entry->size)
                return 0;
            ramdisk = 1;
        } else if (name_is(entry->name, "cmdline")) {
            if (cmdline || entry->size != sizeof(PAYLOAD_CMDLINE))
                return 0;
            for (unsigned i = 0; i < sizeof(PAYLOAD_CMDLINE); i++)
                if (data[offset + i] != PAYLOAD_CMDLINE[i])
                    return 0;
            cmdline = 1;
        } else if (name_is(entry->name, "kernel.ver")) {
            if (version || !entry->size || entry->size > 128 || data[offset + entry->size - 1])
                return 0;
            version = 1;
        } else {
            return 0;
        }
        offset += padded;
    }
    return 0;
}

#ifdef HANDOFF_SCREEN_DIAGNOSTICS
static void report_stage(efi_system_table *system, const char16 *message, efi_status status)
{
    static const char16 hex[] = u"0123456789abcdef";
    char16 value[] = u" EFI status 0x0000000000000000\r\n";
    for (unsigned i = 0; i < 16; ++i)
        value[14 + i] = hex[(status >> ((15 - i) * 4)) & 15];
    system->con_out->output_string(system->con_out, message);
    system->con_out->output_string(system->con_out, value);
    system->bs->stall(15ULL * 1000 * 1000);
}
#endif

efi_status EFIAPI efi_main(efi_handle handle, efi_system_table *system)
{
    static const efi_guid loaded_guid = EFI_LOADED_IMAGE_GUID;
    static const efi_guid fs_guid = EFI_SIMPLE_FILE_SYSTEM_GUID;
    static const efi_guid info_guid = EFI_FILE_INFO_GUID;
    efi_boot_services *bs = system->bs;
    efi_text_output *console = system->con_out;
    efi_loaded_image *loaded = NULL;
    efi_simple_fs *fs = NULL;
    efi_file *root = NULL, *file = NULL;
    uint64_t address = 0, pages = 0;
    uint64_t info[64], info_bytes = sizeof(info);
    efi_status status = EFI_NOT_FOUND;
#ifdef HANDOFF_SCREEN_DIAGNOSTICS
    const char16 *stage = u"Receiver could not open the payload volume.";
    bs->set_watchdog_timer(0, 0, 0, NULL);
#endif

    console->output_string(console, u"XUANYUAN XNUP receiver\r\n");
    if (EFI_ERROR(bs->handle_protocol(handle, &loaded_guid, (void **)&loaded)) ||
        !loaded || !loaded->device ||
        EFI_ERROR(bs->handle_protocol(loaded->device, &fs_guid, (void **)&fs)) || !fs ||
        EFI_ERROR(fs->open_volume(fs, &root)) || !root)
        goto done;
#ifdef HANDOFF_SCREEN_DIAGNOSTICS
    stage = u"Open payload.bin.";
#endif
    if (EFI_ERROR(root->open(root, &file, u"\\EFI\\hakios\\payload.bin", EFI_FILE_MODE_READ, 0)) || !file)
        goto done;
    status = EFI_COMPROMISED_DATA;
#ifdef HANDOFF_SCREEN_DIAGNOSTICS
    stage = u"Read the payload file size.";
#endif
    if (EFI_ERROR(file->get_info(file, &info_guid, &info_bytes, info)) || info_bytes < 16)
        goto done;
    uint64_t size = info[EFI_FILE_INFO_FILE_SIZE_OFFSET / sizeof(uint64_t)];
    if (size < sizeof(struct xnup_header) + sizeof(struct xnup_entry) || size > XNUP_MAX_BYTES)
        goto done;
#ifdef RAM_ONLY_HANDOFF
    pages = (64ULL << 20) / 4096;
#else
    pages = (size + 4095) / 4096;
#endif
#ifdef HANDOFF_SCREEN_DIAGNOSTICS
    stage = u"Allocate the 64 MiB payload window.";
#endif
    status = bs->allocate_pages(AllocateAnyPages, EfiLoaderData, pages, &address);
    if (EFI_ERROR(status)) {
        pages = 0;
        goto done;
    }
    status = EFI_COMPROMISED_DATA;
#ifdef HANDOFF_SCREEN_DIAGNOSTICS
    stage = u"Read or validate XNUP.";
#endif
    for (uint64_t read = 0; read < size;) {
        uint64_t count = size - read;
        if (EFI_ERROR(file->read(file, &count, (void *)(uintptr_t)(address + read))) ||
            !count || count > size - read)
            goto done;
        read += count;
    }
    if (valid_payload((const void *)(uintptr_t)address, size)) {
#ifdef RAM_ONLY_HANDOFF
        file->close(file);
        root->close(root);
#ifdef HANDOFF_UFS_PROBE
        console->output_string(console, u"XNUP ACCEPTED: starting EFI UFS48 probe\r\n");
#else
        console->output_string(console, u"XNUP ACCEPTED: handing off to XNU loader\r\n");
#endif
        /* Keep the payload reservation alive for the loader and its panic buffer. */
#ifdef HANDOFF_SCREEN_DIAGNOSTICS
        bs->stall(5ULL * 1000 * 1000);
#endif
        status = xnup_handoff(handle, system, address);
#ifdef HANDOFF_SCREEN_DIAGNOSTICS
#ifdef HANDOFF_UFS_PROBE
        report_stage(system, u"UFS48 probe returned.", status);
#else
        report_stage(system, u"XNU loader returned.", status);
#endif
#endif
        bs->free_pages(address, pages);
        return status;
#else
        status = 0;
#endif
    }

done:
#ifdef HANDOFF_SCREEN_DIAGNOSTICS
    if (EFI_ERROR(status))
        report_stage(system, stage, status);
#endif
    if (pages)
        bs->free_pages(address, pages);
    if (file)
        file->close(file);
    if (root)
        root->close(root);
    console->output_string(console, EFI_ERROR(status) ?
        u"XNUP REJECTED\r\n" : u"XNUP ACCEPTED: kernel and ramdisk verified\r\n");
    return status;
}
