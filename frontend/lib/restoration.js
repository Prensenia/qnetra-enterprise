// One filename for the BNSS Section 107 fund restoration packet, so the
// download name matches the Section 107 button that produced it.
/** @param {string} caseId @returns {string} */
export function restorationPacketFilename(caseId) {
  return `${caseId}_sec107_restoration.txt`
}
