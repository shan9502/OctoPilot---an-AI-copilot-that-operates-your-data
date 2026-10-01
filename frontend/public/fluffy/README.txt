FLUFFY AGENT AVATAR PACK
========================
23 expressions, each as a transparent PNG and a looping animation.

png/        512x512 transparent PNG, one per expression (static pose)
png_256/    same, 256x256
gif/        384x384 looping GIF (transparent background)
webp/       384x384 animated WebP (transparent, smooth edges - best quality for the web)
preview/    all_expressions.png - overview sheet
avatar.js   tiny helper to switch states from your agent's code
demo.html   open in a browser to try every state (keep the folder structure)

Suggested mapping for an AI agent
  idle          waiting for input
  talking       streaming a reply
  thinking      processing a question
  work          running a task / typing
  search        retrieving documents / web search
  idea          found an answer / suggestion
  confused      didn't understand / error
  thumbs_up     success / confirmed
  celebrate     big success
  wave / hello  greeting on open
  wink, cuddle, happy, shy, excited, cool, read, sleep, coffee_break, point, dance, angry
                personality / easter eggs

Usage
  <img src="webp/idle.webp" width="120" alt="Agent">

  <script src="avatar.js"></script>
  <script>
    const avatar = new FluffyAvatar(document.querySelector('#agent'), { path: 'webp', ext: 'webp' });
    avatar.set('thinking');            // hold a state
    avatar.flash('thumbs_up', 2500);   // play, then return to idle
  </script>

Notes
  - GIF only supports on/off transparency, so its edges are slightly harder than WebP.
    Use WebP (supported by all modern browsers) where you can, GIF as a fallback.
  - Source art is vector-built, so any size or color variant can be re-exported.
