// Evaluate this trusted local helper in functions.exec and call with one present receipt.
async ticket => {
    const file = "'" + ticket.file.replaceAll("'", "''") + "'"
    let offset = 0, step = 390000, data = ""
    if (!Number.isSafeInteger(ticket.bytes) || ticket.bytes < 44) throw Error("缺少音频长度")
    while (offset < ticket.bytes) {
        const n = Math.min(step, ticket.bytes-offset)
        const cmd = "$f=[IO.File]::OpenRead("+file+");try{$f.Position="+offset+
          ";$b=[byte[]]::new("+n+");$i=0;while($i -lt $b.Length){$k=$f.Read($b,$i,$b.Length-$i);if(!$k){throw 'EOF'};$i+=$k};[Convert]::ToBase64String($b)}finally{$f.Dispose()}"
        const r = await tools.exec_command({cmd,max_output_tokens:900000})
        const chunk = r.output.trim()
        if (r.exit_code !== 0 || chunk.length !== 4*Math.ceil(n/3) || /[^A-Za-z0-9+/=]/.test(chunk)) {
            if (step <= 24000) throw Error("取音截断，请重试，禁止登记")
            step = Math.floor(step/6)*3
            continue
        }
        data += chunk
        offset += n
    }
    const raw = Uint8Array.fromBase64(data)
    let crc = -1
    for (const b of raw) {
        crc ^= b
        for (let i=0;i<8;i++) crc = (crc>>>1) ^ (crc & 1 ? 0xedb88320 : 0)
    }
    if (raw.length!==ticket.bytes || !data.startsWith('UklGR') || (~crc>>>0)!==ticket.crc)
        throw Error("音频完整性校验失败，禁止登记")
    audio("data:audio/wav;base64,"+data)
}
