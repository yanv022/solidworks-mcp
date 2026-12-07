import pythoncom, sys
KIND = {1: "FUNC", 2: "GET", 4: "PUT", 8: "PUTREF"}
tlb = pythoncom.LoadTypeLib(r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\sldworks.tlb")
iface = sys.argv[1]; wanted = sys.argv[2:]
for i in range(tlb.GetTypeInfoCount()):
    if tlb.GetDocumentation(i)[0] != iface:
        continue
    ti = tlb.GetTypeInfo(i); attr = ti.GetTypeAttr()
    for j in range(attr.cFuncs):
        fd = ti.GetFuncDesc(j)
        names = ti.GetNames(fd.memid)
        if wanted and names[0] not in wanted:
            continue
        print(f"{iface}.{names[0]}  {KIND[fd.invkind]}  ({', '.join(names[1:])})")
