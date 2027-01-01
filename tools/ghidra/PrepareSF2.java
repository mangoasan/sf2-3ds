// Configure the original image before whole-program analysis.
// @category ShadowFight2
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.mem.Memory;
import ghidra.program.model.mem.MemoryBlock;
import ghidra.program.model.listing.Function;
import ghidra.program.model.symbol.SourceType;

public class PrepareSF2 extends GhidraScript {
    @Override public void run() throws Exception {
        Memory memory = currentProgram.getMemory();
        Address dataStart = toAddr(0x4a89c000L);
        MemoryBlock text = memory.getBlock(toAddr(0x4a000000L));
        if (text.contains(dataStart) && !text.getStart().equals(dataStart)) memory.split(text, dataStart);
        text = memory.getBlock(toAddr(0x4a000000L));
        text.setName("game_text"); text.setRead(true); text.setWrite(false); text.setExecute(true);
        MemoryBlock data = memory.getBlock(dataStart);
        data.setName("game_data"); data.setRead(true); data.setWrite(true); data.setExecute(false);
        long[] addresses = {0x4a000000L,0x4a791144L,0x4a4fa244L,0x4a05dd30L,
            0x4a7528ccL,0x4a752ef8L,0x4a753300L,0x4a75373cL,0x4a7537d8L,
            0x4a75386cL,0x4a69df90L,0x4a69ece0L,0x4a23b5e4L};
        String[] names = {"sf_entry","marmalade_main","IwMain","cocos2d_main_loop",
            "derbh_register_filesystem","dzArchiveAttach","derbh_open","derbh_read",
            "derbh_seek","derbh_close","sf_load_users","sf_attach_content_packs","sf_device_uid_available"};
        for (int i=0;i<addresses.length;++i) {
            Address start=toAddr(addresses[i]);
            disassemble(start);
            Function function=getFunctionAt(start);
            if (function==null) function=createFunction(start,names[i]);
            if (function!=null) function.setName(names[i],SourceType.USER_DEFINED);
        }
        println("SF2 memory configured; code ends at " + dataStart);
    }
}
