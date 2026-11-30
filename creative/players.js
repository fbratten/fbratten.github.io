// Collection and individual work pages connect when the visitor loads a player.
function loadPlayer(box) {
  const {provider, mediaId, title} = box.dataset;
  let src;
  if (provider === 'suno' && /^[0-9a-f-]{36}$/.test(mediaId)) {
    src = 'https://suno.com/embed/' + mediaId;
  } else if (provider === 'youtube' && /^[A-Za-z0-9_-]{11}$/.test(mediaId)) {
    src = 'https://www.youtube-nocookie.com/embed/' + mediaId;
  } else return;
  const frame = document.createElement('iframe');
  frame.title = title + ' - ' + (provider === 'youtube' ? 'YouTube' : 'Suno') + ' player';
  frame.src = src;
  frame.allow = 'autoplay; encrypted-media; picture-in-picture; fullscreen';
  frame.referrerPolicy = 'strict-origin-when-cross-origin';
  frame.allowFullscreen = true;
  frame.tabIndex = 0;
  box.querySelector('[data-player-slot]').replaceChildren(frame);
  return frame;
}

document.addEventListener('click', event => {
  const button = event.target.closest('[data-load-player]');
  if (button) loadPlayer(button.closest('[data-provider]'))?.focus();
});

// Bookmarks shared before the album had its own page still open the player.
const albumLink = document.querySelector('[data-album-link]');
if (albumLink && location.hash === '#both-sides-of-the-bay') {
  location.replace(albumLink.href);
}

const albumPlayer = document.querySelector('[data-album-player]');
if (albumPlayer) {
  const tracks = [...albumPlayer.querySelectorAll('[data-track-id]')];
  const frame = albumPlayer.querySelector('iframe');
  let selected = 0;

  for (const button of albumPlayer.querySelectorAll('[data-step]')) {
    button.hidden = false;
    button.addEventListener('click', () => {
      tracks[selected].hidden = true;
      selected = (selected + Number(button.dataset.step) + tracks.length) % tracks.length;
      const track = tracks[selected];
      track.hidden = false;
      frame.title = track.querySelector('strong').textContent + ' - Suno player';
      frame.src = 'https://suno.com/embed/' + track.dataset.trackId;
    });
  }
}
