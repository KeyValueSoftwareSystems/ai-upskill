# translate_poster

Pick me when: the marketer asks for a finished poster in another language: a translation, a Hindi version, a Spanish version.
Uses: get_brand_details, check_copy, check_fit

## Steps

1. Find the finished poster. It is the last poster in this conversation, or the words the marketer gave. Copy its headline, its subheadline and its body. Work only from these three lines.
2. Translate the three lines first, and only translate. Do not shorten, do not add and do not rewrite. Write each line fully in the asked language, in its own script: a Hindi line is in Hindi letters. Keep each product name and the brand name exactly as written in English, in Latin letters. Keep each number and each unit as it is, in the same digits.
3. Check the translation against the English lines: the same facts, the same names, the same numbers, and no English words except the names.
4. If a line is over the brand's word limit, shorten it only by dropping words. Never add words, and never write the line again in other words. Call check_copy with the translated lines. If it lists problems, fix them the same way and check again.
5. Call check_fit with the translated headline and subheadline. If a box does not fit, write a shorter line with the same meaning, and call check_fit again until every box fits.
6. Call get_brand_details for the product. As the poster's sources, list only ids that this call returned. Never copy the sources of the finished poster.
7. Answer with a poster that holds exactly the lines from step 5, in the asked language. Copy the finished poster's picture description word for word, in English, and change nothing in it.
8. If you must repair the poster after a check, keep every line in the asked language. A repair never turns a line back into English.
9. One poster holds one language. Asked for several languages, make the first one, and tell the marketer to ask for the next.
