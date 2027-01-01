/** Steps shared by the tours of the RFID apps. */

export const fitsTheScreen = (content, trigger) => ({
    content,
    trigger,
    run() {
        const { right } = this.anchor.getBoundingClientRect();
        // A browser may round half a pixel up.
        if (right > window.innerWidth + 1) {
            throw new Error(`${content}: it ends at ${right}, the screen at ${window.innerWidth}`);
        }
    },
});
