; NR 1.3.3 native motion commit, BEFORE engine position/proxy synchronization.
; RBX = CSChrPhysicsModule, [RBP-39h] = pending world position (float4).
; Preserve the interrupted instruction's complete volatile state and flags.
EXTERN Arena2DCommitCandidate:PROC
EXTERN Arena2DCommitOriginal:QWORD
.code
Arena2DCommitHook PROC
    pushfq
    push rax
    push rcx
    push rdx
    push r8
    push r9
    push r10
    push r11
    sub rsp, 80h
    movaps [rsp+20h], xmm0
    movaps [rsp+30h], xmm1
    movaps [rsp+40h], xmm2
    movaps [rsp+50h], xmm3
    movaps [rsp+60h], xmm4
    movaps [rsp+70h], xmm5
    mov rcx, rbx
    lea rdx, [rbp-39h]
    call Arena2DCommitCandidate
    movaps xmm0, [rsp+20h]
    movaps xmm1, [rsp+30h]
    movaps xmm2, [rsp+40h]
    movaps xmm3, [rsp+50h]
    movaps xmm4, [rsp+60h]
    movaps xmm5, [rsp+70h]
    add rsp, 80h
    pop r11
    pop r10
    pop r9
    pop r8
    pop rdx
    pop rcx
    pop rax
    popfq
    jmp QWORD PTR [Arena2DCommitOriginal]
Arena2DCommitHook ENDP
END
