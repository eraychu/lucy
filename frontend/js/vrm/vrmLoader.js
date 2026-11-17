import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { VRMLoaderPlugin, VRMUtils } from '@pixiv/three-vrm';

/**
 * VRM yükleyici — Riko'nun client/core/vrmLoader.js portu.
 *
 * `VRMLoaderPlugin` her zaman kayıtlıdır. `VRMAnimationLoaderPlugin` (gevşek
 * .vrma dosyaları için) OPSİYONELDİR: paket (.pak) klip yolu onu gerektirmez,
 * bu yüzden paket dışı bir ortamda yoksa uygulama yine çalışır.
 *
 * Optimizasyon adımları (removeUnnecessaryVertices / combineSkeletons /
 * combineMorphs) performansı belirgin artırır; sürümde yoksa sessizce atlanır.
 */
export async function loadVRM(path) {
  const loader = new GLTFLoader();
  loader.register((parser) => new VRMLoaderPlugin(parser));

  // .vrma yükleyicisini opsiyonel kaydet (varsa).
  try {
    const anim = await import('@pixiv/three-vrm-animation');
    if (anim?.VRMAnimationLoaderPlugin) {
      loader.register((parser) => new anim.VRMAnimationLoaderPlugin(parser));
      console.log('[vrm] three-vrm-animation eklendi (.vrma desteği)');
    }
  } catch (e) {
    console.log('[vrm] three-vrm-animation yok — paket klip yolu kullanılacak');
  }

  const gltf = await loader.loadAsync(path);
  const vrm = gltf.userData.vrm;

  try {
    VRMUtils.removeUnnecessaryVertices?.(gltf.scene);
    VRMUtils.combineSkeletons?.(gltf.scene);
    VRMUtils.combineMorphs?.(vrm);
  } catch (e) {
    console.warn('[vrm] optimizasyon adımı atlandı:', e?.message || e);
  }

  vrm.scene.traverse((obj) => {
    obj.frustumCulled = false;
    obj.castShadow = true;
  });

  // VRM 0.x modelleri +Z ileriye döndür (VRM 1.0'da no-op).
  try { VRMUtils.rotateVRM0(vrm); } catch { /* yoksay */ }

  return { vrm, loader };
}
