export default function ConsentNotice({ acknowledged, onAcknowledge }) {
  return (
    <section className="card consent-card" aria-label="Privacy and Free Tier Consent">
      <h2>Privacy &amp; Free-Tier Notice</h2>
      <p>
        RoomIQ uses Google Gemini Developer API Free Tier for primary design reasoning and
        Roboflow Serverless for room segmentation and depth. Google states that Free Tier
        content may be used to improve Google products. Please upload only non-sensitive room
        photos.
      </p>
      <label className="consent-toggle">
        <input
          type="checkbox"
          checked={acknowledged}
          onChange={(e) => onAcknowledge(e.target.checked)}
        />
        <span>I understand and consent to processing non-sensitive room images.</span>
      </label>
    </section>
  );
}
