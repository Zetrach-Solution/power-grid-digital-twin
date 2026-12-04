// A minimal PMTiles v3 archive for the place-name tests: one directory entry that stands for every tile from zoom 4 to zoom 7, each the same vector tile with one `Anno` point
// (a prefecture name). Built by hand so a test does not depend on the network: header, one root directory, one tile, no compression.

const varint = (n: number): number[] => {
  const out: number[] = [];
  let v = n;
  while (v > 127) {
    out.push((v % 128) | 128);
    v = Math.floor(v / 128);
  }
  out.push(v);
  return out;
};
const zigzag = (n: number) => (n << 1) ^ (n >> 31);
const field = (num: number, wire: number) => varint((num << 3) | wire);
const bytesField = (num: number, b: number[]) => [...field(num, 2), ...varint(b.length), ...b];
const str = (s: string) => [...new TextEncoder().encode(s)];

/** One vector tile: layer "Anno", one point feature with vt_code 140 and the given text. */
export function vectorTile(text: string): number[] {
  const value = (v: number[]) => bytesField(4, v);
  const feature = [
    ...bytesField(2, [0, 0, 1, 1]), // tags: key 0 -> value 0 (vt_code), key 1 -> value 1 (vt_text)
    ...field(3, 0),
    ...varint(1), // point
    ...bytesField(4, [9, ...varint(zigzag(2048)), ...varint(zigzag(2048))]),
  ];
  const layer = [
    ...field(15, 0),
    ...varint(2),
    ...bytesField(1, str("Anno")),
    ...bytesField(2, feature),
    ...bytesField(3, str("vt_code")),
    ...bytesField(3, str("vt_text")),
    ...value([...field(4, 0), ...varint(140)]),
    ...value([...bytesField(1, str(text))]),
    ...field(5, 0),
    ...varint(4096),
  ];
  return bytesField(3, layer);
}

const u64 = (n: number) => {
  const b = Buffer.alloc(8);
  b.writeBigUInt64LE(BigInt(n));
  return b;
};

/** The archive's bytes. */
export function pmtilesArchive(text: string): Buffer {
  const tile = Buffer.from(vectorTile(text));
  const FIRST = 85; // the first tile id of zoom 4
  const LAST = 349524; // the last tile id of zoom 9: the map frames the area between zoom 7 and 9, whatever the canvas size
  const dir = Buffer.from([
    ...varint(1), // one entry
    ...varint(FIRST), // tile id
    ...varint(LAST - FIRST + 1), // run length: the same tile for every id
    ...varint(tile.length), // length
    ...varint(1), // offset + 1 (the first tile's own offset is 0)
  ]);
  const rootOffset = 127;
  const jsonOffset = rootOffset + dir.length;
  const tileOffset = jsonOffset;
  const header = Buffer.alloc(127);
  header.write("PMTiles", 0, "latin1");
  header[7] = 3;
  const nums = [rootOffset, dir.length, jsonOffset, 0, tileOffset, 0, tileOffset, tile.length, LAST - FIRST + 1, 1, 1];
  nums.forEach((n, i) => u64(n).copy(header, 8 + i * 8));
  header[96] = 1; // clustered
  header[97] = 1; // internal compression: none
  header[98] = 1; // tile compression: none
  header[99] = 1; // tile type: MVT
  header[100] = 4; // min zoom
  header[101] = 9; // max zoom
  header.writeInt32LE(1200000000, 102); // min lon 120 e7
  header.writeInt32LE(240000000, 106); // min lat 24 e7
  header.writeInt32LE(1500000000, 110); // max lon 150 e7
  header.writeInt32LE(460000000, 114); // max lat 46 e7
  header[118] = 6;
  header.writeInt32LE(1360000000, 119);
  header.writeInt32LE(344000000, 123);
  return Buffer.concat([header, dir, tile]);
}

/** Answers a range request on the archive the way a static file server does. */
export function rangeResponse(
  archive: Buffer,
  rangeHeader: string | undefined,
): {
  status: number;
  headers: Record<string, string>;
  body: Buffer;
} {
  const m = /bytes=(\d+)-(\d+)?/.exec(rangeHeader ?? "");
  if (!m)
    return {
      status: 200,
      headers: { "content-type": "application/octet-stream", "access-control-allow-origin": "*" },
      body: archive,
    };
  const start = Number(m[1]);
  const end = Math.min(m[2] ? Number(m[2]) : archive.length - 1, archive.length - 1);
  return {
    status: 206,
    headers: {
      "content-type": "application/octet-stream",
      "content-range": `bytes ${start}-${end}/${archive.length}`,
      "accept-ranges": "bytes",
      "access-control-allow-origin": "*",
      "access-control-expose-headers": "content-range, etag",
    },
    body: archive.subarray(start, end + 1),
  };
}
