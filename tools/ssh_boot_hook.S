/* Official 6.02 bootin main hook. Local implementation of Erlla's documented
 * double-fork startup. No libc calls; parent resumes original main+4.
 */
.text
.global _start
_start:
    stp x0, x1, [sp, #-256]!
    stp x2, x3, [sp, #16]
    stp x4, x5, [sp, #32]
    stp x6, x7, [sp, #48]
    stp x8, x9, [sp, #64]
    stp x10, x11, [sp, #80]
    stp x12, x13, [sp, #96]
    stp x14, x15, [sp, #112]
    stp x16, x17, [sp, #128]
    stp x18, x19, [sp, #144]
    stp x20, x21, [sp, #160]
    stp x22, x23, [sp, #176]
    stp x24, x25, [sp, #192]
    stp x26, x27, [sp, #208]
    stp x28, x29, [sp, #224]
    mrs x1, nzcv
    stp x30, x1, [sp, #240]
    mov x0, #17
    mov x1, #0
    mov x2, #0
    mov x3, #0
    mov x4, #0
    mov x8, #220                 // clone(SIGCHLD, 0, 0, 0, 0)
    svc #0
    cmp x0, #0
    b.lt resume_parent
    b.eq child
    mov x19, x0
wait_child:
    mov x0, x19
    mov x1, #0
    mov x2, #0
    mov x3, #0
    mov x8, #260                 // wait4: reap the intermediate child
    svc #0
    cmn x0, #4                  // -EINTR
    b.eq wait_child
resume_parent:
    ldp x30, x1, [sp, #240]
    msr nzcv, x1
    ldp x2, x3, [sp, #16]
    ldp x4, x5, [sp, #32]
    ldp x6, x7, [sp, #48]
    ldp x8, x9, [sp, #64]
    ldp x10, x11, [sp, #80]
    ldp x12, x13, [sp, #96]
    ldp x14, x15, [sp, #112]
    ldp x16, x17, [sp, #128]
    ldp x18, x19, [sp, #144]
    ldp x20, x21, [sp, #160]
    ldp x22, x23, [sp, #176]
    ldp x24, x25, [sp, #192]
    ldp x26, x27, [sp, #208]
    ldp x28, x29, [sp, #224]
    ldp x0, x1, [sp], #256
    stp x29, x30, [sp, #-64]!    // replay official overwritten prologue
    b boot_resume               // linker-defined absolute symbol, JUMP26 relocation
child:
    mov x8, #157                 // setsid
    svc #0
    mov x0, #17
    mov x1, #0
    mov x2, #0
    mov x3, #0
    mov x4, #0
    mov x8, #220
    svc #0
    cbnz x0, child_exit          // intermediate child or clone failure
    sub sp, sp, #80
    adr x0, sshd
    adr x3, opt_config
    stp x0, x3, [sp]
    adr x3, config
    adr x4, opt_log
    stp x3, x4, [sp, #16]
    adr x3, logfile
    stp x3, xzr, [sp, #32]
    adr x3, library_path
    stp x3, xzr, [sp, #48]
    mov x1, sp
    add x2, sp, #48
    mov x8, #221                 // execve(sshd, argv, envp)
    svc #0
child_exit:
    mov x0, #0
    mov x8, #93
    svc #0
    b child_exit
sshd: .asciz "/usr/sbin/sshd"
opt_config: .asciz "-f"
config: .asciz "/usr/ssh/sshd_config"
opt_log: .asciz "-E"
logfile: .asciz "/tmp/sshd.log"
library_path: .asciz "LD_LIBRARY_PATH=/usr/lib:/lib"
