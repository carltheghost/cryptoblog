/** Convert TessStorage / IPFS CID to a display URL */
export function ipfsToUrl(cid: string): string {
  if (!cid) return "";
  if (/^https?:\/\//i.test(cid) || cid.startsWith("/")) return cid;
  const hash = cid.replace(/^ipfs:\/\//, "");
  return `https://ipfs.io/ipfs/${hash}`;
}
