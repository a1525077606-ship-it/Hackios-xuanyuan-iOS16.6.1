// RAM-only container: shim + 3 MiB FD + 64 MiB FAT payload.
// Retain the payload in the OEM Kernel reserved range, never copy it to DDR
// that was not reserved by this platform. x0 remains the incoming FDT pointer.
.text
.global _Head, _Payload, _Rejected
_Head:
  adr x1, _Payload
  b _Start
  .quad 0xA7100000
  .quad (_Payload - _Head + 0x300000 + 0x4000000)
  .quad 0, 0, 0, 0
  .ascii "ARM\x64"
  .long 0
_Start:
  add x20, x1, #0x300, lsl #12
  ldr x2, =0x4000000
  ldr x3, =0x31504159554E5855
  ldr x4, =0xA8000000
  cmp x20, x4
  b.lo _Rejected
  add x4, x20, x2
  ldr x5, =0xB8000000
  cmp x4, x5
  b.hi _Rejected
  // These bounds also keep the complete FD source above A7D00000,
  // disjoint from the FD destination A7100000..A7400000 and its code.
  mov x4, x1
  ldr x5, =0xA7100000
  ldr x6, =0x300000
1:
  ldp x7, x8, [x4], #16
  stp x7, x8, [x5], #16
  subs x6, x6, #16
  b.ne 1b
  mov x1, x20
  ldr x5, =0xA7100000
  br x5
_Rejected:
  wfe
  b _Rejected
  .ltorg
  .balign 16
_Payload:
