"""Native r10 SLVS error-policy replay, including the captured 267 > 255 case."""
import json
from pathlib import Path
import struct
import sys

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_PC, UC_ARM_REG_LR, UC_ARM_REG_SP

from test_hs4k_cp import load_cp_uc
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/"tools/memdbg"))
from memdbg_host import validate_patch_plan


def verify():
    plan=json.loads((ROOT/"tools/memdbg/plans/archive/hs58k_pre_standalone/hs58k_agy_r10_c0036_slvs_no_force_exception.json").read_text("utf-8"))
    assert validate_patch_plan(plan)["valid"]
    mu,meta,_,syms=load_cp_uc(ROOT/"build/dev/cp-hs58k-r10-restored")
    assert meta["cp_sha256"]=="2aac9ab42c5e90adf48bd821643d908c0d0269d549c7fbf4e12249f94f9ca8f3"
    # Reproduce the runtime policy bytes (not the uninitialized file image).
    mu.mem_write(0x104C4F0,bytes.fromhex("ffffffff0101ffff"))
    for guard in plan["guards"]:
        expected=bytes.fromhex(guard["expected"])
        assert bytes(mu.mem_read(int(guard["va"],0),len(expected)))==expected
    for patch in plan["patches"]:
        old=bytes.fromhex(patch["old"])
        assert bytes(mu.mem_read(int(patch["va"],0),len(old)))==old
        mu.mem_write(int(patch["va"],0),bytes.fromhex(patch["new"]))
    assert struct.unpack("<8I",mu.mem_read(syms["k58_tune"],32))==(424,3392,0x1c3501,600,1,783,1630,0x260b03)
    assert bytes(mu.mem_read(0x104C4F0,8))==bytes.fromhex("ffffffff0001ffff")
    delta=json.loads((ROOT/"tools/memdbg/plans/archive/hs58k_pre_standalone/hs58k_r10_c0036_slvs_no_backup_delta.json").read_text("utf-8"))
    assert validate_patch_plan(delta)["valid"] and len(delta["patches"])==1
    for guard in delta["guards"]:
        expected=bytes.fromhex(guard["expected"])
        assert bytes(mu.mem_read(int(guard["va"],0),len(expected)))==expected
    dp=delta["patches"][0]
    assert int(dp["va"],0)==0x104C4F5 and dp["old"]=="01" and dp["new"]=="00"
    mu.mem_write(0x104C4F5,b"\0")
    assert bytes(mu.mem_read(0x104C4F0,8))==bytes.fromhex("ffffffff0000ffff")
    mu.mem_write(0x104C4F5,b"\1")
    obj,stop,stack=0x2010000,0x207F000,0x2060000
    scenario={}
    observed=[]
    def ret(value=0):
        mu.reg_write(UC_ARM_REG_R0,value)
        mu.reg_write(UC_ARM_REG_PC,mu.reg_read(UC_ARM_REG_LR))
    def hook(u,pc,_size,_data):
        if pc==0x89988C: ret(scenario["overflow"])
        elif pc==0x8998A8: ret(scenario["increment"])
        elif pc==0xA32386:
            address=u.reg_read(UC_ARM_REG_R0)
            message=bytes(u.mem_read(address,100)).split(b"\0",1)[0].decode("ascii",errors="replace")
            scenario["logs"].append(message)
            ret()
        elif pc==0x55BAF4:
            scenario["exception_setup"]+=1; ret()
        elif pc in (0x899480,0x8994CC):
            # Retain the real 89965C gate/counter, stub its backup I/O only.
            scenario["backup_io"].append(pc); ret()
        elif pc==0x3459D8:
            assert u.reg_read(UC_ARM_REG_R0)==0
            scenario["null_write"]=True
            u.emu_stop()
    mu.hook_add(UC_HOOK_CODE,hook)
    for policy,backup in ((1,1),(0,1),(1,0),(0,0)):
        for initial,increment,overflow in ((0,0,0),(254,1,0),(255,1,0),(226,41,0),(0,0,1)):
            scenario.update(increment=increment,overflow=overflow,logs=[],exception_setup=0,null_write=False,backup_io=[])
            mu.mem_write(0x104C6F0,b"\0")
            mu.mem_write(obj,bytes(96))
            mu.mem_write(obj+44,struct.pack("<I",7))  # RX1 inactive
            mu.mem_write(obj+60,struct.pack("<H",26))
            mu.mem_write(obj+64,struct.pack("<I",initial))
            mu.mem_write(0x104C4F4,bytes([policy]))
            mu.mem_write(0x104C4F5,bytes([backup]))
            mu.reg_write(UC_ARM_REG_R0,obj)
            mu.reg_write(UC_ARM_REG_SP,stack)
            mu.reg_write(UC_ARM_REG_LR,stop|1)
            mu.emu_start(0x345911,stop,count=10000)
            total=initial+increment
            error=bool(overflow or total>255)
            assert struct.unpack("<I",mu.mem_read(obj+64,4))[0]==total
            assert scenario["null_write"]==(error and policy==1)
            assert any("sumErrorCount" in s for s in scenario["logs"])==(total>255)
            assert scenario["backup_io"]==([0x899480,0x8994CC] if error and backup else [])
            assert mu.mem_read(0x104C6F0,1)[0]==int(error and backup)
            if not scenario["null_write"]:
                assert mu.reg_read(UC_ARM_REG_PC)==stop
                assert mu.reg_read(UC_ARM_REG_SP)==stack
                assert mu.reg_read(UC_ARM_REG_R0)==int(error)
            observed.append({"policy":policy,"backup":backup,"total":total,"overflow":overflow,
                             "forced_exception":scenario["null_write"],"error_logged":error})
    # Exact undo preimages, including the original C0036 tune's full 32 bytes.
    mu.mem_write(0x104C4F4,b"\0")
    mu.mem_write(0x104C4F5,b"\1")
    for patch in reversed(plan["patches"]):
        address=int(patch["va"],0)
        new,old=bytes.fromhex(patch["new"]),bytes.fromhex(patch["old"])
        assert bytes(mu.mem_read(address,len(new)))==new
        mu.mem_write(address,old)
    assert bytes(mu.mem_read(0x104C4F0,8))==bytes.fromhex("ffffffff0101ffff")
    return {"status":"PASS_OFFLINE_ONLY","cases":observed,"undo":"PASS",
            "scope":"Native branch replay; hardware stability and RX error cause remain unverified"}


if __name__=="__main__": print(json.dumps(verify(),indent=2))
