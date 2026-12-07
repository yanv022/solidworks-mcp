import pythoncom, sys
tlb = pythoncom.LoadTypeLib(r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\swconst.tlb")
want = sys.argv[1:]
for i in range(tlb.GetTypeInfoCount()):
    ti = tlb.GetTypeInfo(i)
    name = tlb.GetDocumentation(i)[0]
    if not any(w.lower() in name.lower() for w in want):
        continue
    attr = ti.GetTypeAttr()
    print("==", name)
    for j in range(attr.cVars):
        va = ti.GetVarDesc(j)
        print("  ", ti.GetNames(va.memid)[0], "=", va.value)
