import { Resolver } from 'node:dns/promises';
import { get } from 'node:https';
import { BlockList, isIPv4 } from 'node:net';
import { z } from 'zod';

const MAX_BYTES = 12 * 1024 * 1024;
const resolver = new Resolver({ timeout: 2500, tries: 1 });
const privateAddresses = new BlockList();
for (const [address, bits] of [
  ['0.0.0.0', 8], ['10.0.0.0', 8], ['100.64.0.0', 10], ['127.0.0.0', 8],
  ['168.63.129.16', 32], ['169.254.0.0', 16], ['172.16.0.0', 12],
  ['192.0.0.0', 24], ['192.0.2.0', 24], ['192.88.99.0', 24], ['192.168.0.0', 16],
  ['198.18.0.0', 15], ['198.51.100.0', 24], ['203.0.113.0', 24], ['224.0.0.0', 3],
]) privateAddresses.addSubnet(address, bits, 'ipv4');

export const referenceUrlInput = {
  urls: z.array(z.string().url().max(8192)).min(1).max(10).describe('Public HTTPS image URLs copied from an image service, in reference order'),
};

export async function fetchReferenceImage(url, signal = AbortSignal.timeout(20000), redirects = 0) {
  const target = new URL(url);
  if (target.protocol !== 'https:' || target.username || target.password || target.port || redirects > 3) {
    throw Error('Use a public HTTPS image URL');
  }
  const addresses = isIPv4(target.hostname) ? [target.hostname] : await resolver.resolve4(target.hostname);
  if (!addresses.length || addresses.some(address => privateAddresses.check(address))) {
    throw Error('Use a public image host');
  }
  const address = addresses[0];
  const response = await new Promise((resolve, reject) => {
    // Pin the resolved public IP; TLS still validates the original hostname.
    get(target, { signal, family: 4, agent: false, lookup: (_, options, callback) =>
      options.all ? callback(null, [{ address, family: 4 }]) : callback(null, address, 4),
    }, resolve).on('error', reject);
  });
  try {
    if ([301, 302, 303, 307, 308].includes(response.statusCode) && response.headers.location) {
      response.destroy();
      return await fetchReferenceImage(new URL(response.headers.location, target).href, signal, redirects + 1);
    }
    if (response.statusCode !== 200) throw Error(`Image server replied HTTP ${response.statusCode}`);
    if (Number(response.headers['content-length']) > MAX_BYTES) throw Error('Image exceeds 12 MB');
    const chunks = [];
    let length = 0;
    for await (const chunk of response) {
      length += chunk.length;
      if (length > MAX_BYTES) throw Error('Image exceeds 12 MB');
      chunks.push(chunk);
    }
    if (!length) throw Error('Image response was empty');
    return Buffer.concat(chunks, length);
  } finally {
    response.destroy();
  }
}

export async function importReferenceUrls(urls, store) {
  const uploaded = [];
  const failed = [];
  const deadline = AbortSignal.timeout(25000);
  for (const [index, url] of urls.entries()) {
    try {
      const image = await store(await fetchReferenceImage(url, deadline));
      uploaded.push({ index: index + 1, image, name: image });
    } catch (error) {
      failed.push({ index: index + 1, error: error.name === 'AbortError' || error.name === 'TimeoutError'
        ? 'Image download timed out' : String(error.message).slice(0, 200) });
    }
  }
  return { uploaded, failed };
}
