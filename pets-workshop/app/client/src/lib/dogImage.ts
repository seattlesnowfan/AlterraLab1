// Local SVG placeholder shown when a dog has no photo or the photo host is
// unreachable. Breed-accurate photos now come from the API (Dog.image_url,
// populated at seed time from the Dog CEO CDN — Epic 6); this is just the fallback.
// Base64 so it is safe inside any quote style / HTML attribute.
const FALLBACK_SVG =
  "<svg xmlns='http://www.w3.org/2000/svg' width='500' height='350'>" +
  "<rect width='100%' height='100%' fill='#1e293b'/>" +
  "<text x='50%' y='50%' fill='#64748b' font-family='sans-serif' font-size='20' " +
  "text-anchor='middle' dominant-baseline='middle'>Photo unavailable</text></svg>";

export const DOG_IMAGE_FALLBACK =
  `data:image/svg+xml;base64,${Buffer.from(FALLBACK_SVG).toString('base64')}`;
