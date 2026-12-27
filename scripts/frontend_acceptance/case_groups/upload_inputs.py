"""Selection, attachment previews, rich clipboard and excess originals."""

SITES = {
    "uploads-attachments": {
        57: ("await sources", "mixed(p,strip,initial,raster,original,files(p),input,commandWrites)"),
        62: ("accept", "chooser(one)"),
        73: ("attachment-error", "replace(p,original,newer,files(p),input)"),
        76: ("乙.txt", "file(files(p),await sources(),newer,commandWrites)"),
        79: ("预览图片", "image(p,files(p),await sources(),original,commandWrites)"),
        103: ("选择后", "retired(input,files(p),commandWrites)"),
        224: ("预览图片", "busy(p,add(p),files(p),input)"),
        233: ("当前暂不能", "blocked(p,input,prevented,files(p),commandWrites)"),
        277: ("commandWrites", "png(p,input,files(p),commandWrites)"),
        324: ("已改动", "changed(p,mode,input)"),
        374: ("info.lengths", "clipboard(info)"),
        405: ("active(no)", "limit(p,panel,no,files(p),preview(p),commandWrites)"),
        415: ("preview", "kept(p,preview(p),input,commandWrites)"),
        437: ("panel.count", "over(p,panel,files(p),commandWrites)"),
        440: ("attachment-error", "depart(p,panel,commandWrites)"),
    },
    "proof-mid-image-paths": {53: ("result", "native(source,result)")},
}
CASES = {
    f"W16-{n:03}"
    for n in (5, 7, 9, 17, 19, *range(22, 27), *range(28, 34), 35, 36, 41, 59, *range(77, 83), 85, 172)
}
