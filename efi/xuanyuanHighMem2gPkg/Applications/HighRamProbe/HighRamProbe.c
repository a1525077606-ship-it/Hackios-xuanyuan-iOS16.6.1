#include <Uefi.h>
#include <Library/BaseMemoryLib.h>
#include <Library/CacheMaintenanceLib.h>
#include <Library/MemoryAllocationLib.h>
#include <Library/UefiBootServicesTableLib.h>
#include <Library/UefiLib.h>

#define PROBE_BASE  0x900000000ULL
#define PROBE_SIZE  0x050000000ULL
#define PROBE_STEP  0x00200000ULL
#define SAMPLES    (PROBE_SIZE / PROBE_STEP)

STATIC UINT64 Saved[SAMPLES];

EFI_STATUS EFIAPI UefiMain (IN EFI_HANDLE ImageHandle, IN EFI_SYSTEM_TABLE *SystemTable)
{
  EFI_MEMORY_DESCRIPTOR *Map, *D;
  EFI_STATUS Status;
  UINTN Size = 0, Key, Stride, Offset, I, Pass, EventIndex;
  UINT32 Version;
  BOOLEAN Reserved = FALSE, Failed = FALSE;
  volatile UINT64 *Word;
  UINT64 Expected, Actual, FailedAt = 0;
  EFI_INPUT_KEY Input;

  (VOID)ImageHandle;
  (VOID)SystemTable;
  gST->ConOut->SetAttribute (gST->ConOut, EFI_WHITE | EFI_BACKGROUND_BLACK);
  gST->ConOut->ClearScreen (gST->ConOut);
  Print (L"HIGH RAM PROBE v1\r\nBase %lx  bytes %lx\r\n", PROBE_BASE, PROBE_SIZE);
  Print (L"Reserved RAM only; sparse test, not full RAM qualification.\r\n");
  Status = gBS->GetMemoryMap (&Size, NULL, &Key, &Stride, &Version);
  if (Status != EFI_BUFFER_TOO_SMALL) { goto Stop; }
  Size += 32 * Stride;
  Map = AllocatePool (Size);
  if (Map == NULL) { Status = EFI_OUT_OF_RESOURCES; goto Stop; }
  Status = gBS->GetMemoryMap (&Size, Map, &Key, &Stride, &Version);
  if (!EFI_ERROR (Status)) {
    for (Offset = 0; Offset + Stride <= Size; Offset += Stride) {
      D = (EFI_MEMORY_DESCRIPTOR *)((UINT8 *)Map + Offset);
      if (D->Type == EfiReservedMemoryType && D->PhysicalStart <= PROBE_BASE &&
          D->PhysicalStart + EFI_PAGES_TO_SIZE (D->NumberOfPages) >= PROBE_BASE + PROBE_SIZE) {
        Reserved = TRUE;
      }
    }
  }
  FreePool (Map);
  if (EFI_ERROR (Status)) { goto Stop; }
  if (!Reserved) { Status = EFI_ACCESS_DENIED; Print (L"RESERVED MAP MISSING; no writes performed.\r\n"); goto Stop; }
  Print (L"MAP RESERVED OK\r\nSaving %u words, one per 2 MiB...\r\n", (UINT32)SAMPLES);
  for (I = 0; I < SAMPLES; I++) {
    Word = (volatile UINT64 *)(UINTN)(PROBE_BASE + I * PROBE_STEP);
    WriteBackInvalidateDataCacheRange ((VOID *)(UINTN)Word, sizeof (*Word));
    Saved[I] = *Word;
  }
  for (Pass = 0; Pass < 2; Pass++) {
    for (I = 0; I < SAMPLES; I++) {
      Word = (volatile UINT64 *)(UINTN)(PROBE_BASE + I * PROBE_STEP);
      Expected = ((PROBE_BASE + I * PROBE_STEP) ^ 0xA55AA55A5AA55AA5ULL);
      if (Pass != 0) { Expected = ~Expected; }
      *Word = Expected;
      WriteBackInvalidateDataCacheRange ((VOID *)(UINTN)Word, sizeof (*Word));
    }
    for (I = 0; I < SAMPLES; I++) {
      Word = (volatile UINT64 *)(UINTN)(PROBE_BASE + I * PROBE_STEP);
      Expected = ((PROBE_BASE + I * PROBE_STEP) ^ 0xA55AA55A5AA55AA5ULL);
      if (Pass != 0) { Expected = ~Expected; }
      WriteBackInvalidateDataCacheRange ((VOID *)(UINTN)Word, sizeof (*Word));
      Actual = *Word;
      if (Actual != Expected && !Failed) {
        Failed = TRUE; FailedAt = (UINT64)(UINTN)Word;
        Print (L"MISMATCH %lx expected %lx actual %lx\r\n", FailedAt, Expected, Actual);
      }
    }
    Print (L"PASS %u checked\r\n", (UINT32)(Pass + 1));
  }
  for (I = 0; I < SAMPLES; I++) {
    Word = (volatile UINT64 *)(UINTN)(PROBE_BASE + I * PROBE_STEP);
    *Word = Saved[I];
    WriteBackInvalidateDataCacheRange ((VOID *)(UINTN)Word, sizeof (*Word));
  }
  Status = Failed ? EFI_DEVICE_ERROR : EFI_SUCCESS;
  Print (L"RESTORED %u words\r\n", (UINT32)SAMPLES);
Stop:
  Print (L"HIGH_RAM_RESULT status=%r\r\n", Status);
  Print (L"Screen will stay here. Any key returns to menu.\r\n");
  if (gST->ConIn != NULL) {
    gST->ConIn->Reset (gST->ConIn, FALSE);
    gBS->Stall (1000000);
    gST->ConIn->Reset (gST->ConIn, FALSE);
    gBS->WaitForEvent (1, &gST->ConIn->WaitForKey, &EventIndex);
    gST->ConIn->ReadKeyStroke (gST->ConIn, &Input);
  } else {
    for (;;) { gBS->Stall (100000); }
  }
  return Status;
}
